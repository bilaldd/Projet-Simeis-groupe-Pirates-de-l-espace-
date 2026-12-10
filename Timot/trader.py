from game import GameActor

class Trader(GameActor):
    def __init__(self, sdk, player_id, station_id, msg):
        GameActor.__init__(self, msg)
        self.player_id = player_id
        self.station_id = station_id
        self.sdk = sdk
        self.alive = True

        # Variables de synchronisation avec le Ship
        self.demande_vidage_ship = None
        self.quantite_a_liberer = 0
        self.dernier_bilan = None
        self.vaisseau_revenu = False  # Passe à True dès le 1er retour du vaisseau à la station

    # Au démarrage, on n'embauche PAS encore le Trader pour éviter de payer son salaire pendant le 1er vol
    def init(self):
        self.log("Init trader (en attente du 1er aller-retour du vaisseau)")

    def _embaucher_et_assigner_trader(self):
        if getattr(self, "trader_embauche", False):
            return
        try:
            reponse_embauche = self.sdk.hire_crew(self.station_id, "trader")
            trader_id = reponse_embauche["id"]
            self.sdk.assign_trader_to_station(self.station_id, trader_id)
            self.trader_embauche = True
            self.log(f"1er aller-retour terminé ! Trader embauché (ID: {trader_id}) et assigné.")
        except Exception as e:
            self.log(f"Impossible d'embaucher le Trader pour l'instant ({e})")

    # Réception des messages envoyés par le Ship
    def handle_message(self, src, msg):
        super().handle_message(src, msg)  # LAISSEZ ÇA ICI SVP

        if not isinstance(msg, dict):
            return

        msg_type = msg.get("type")

        # 1. Bilan envoyé par le Ship dès qu'il revient à la station après son aller-retour
        if msg_type == "bilan_boucle":
            self.vaisseau_revenu = True
            self.dernier_bilan = msg
            self.log(
                f"Bilan reçu du Ship {msg.get('ship_id')} : "
                f"Durée = {msg.get('temps_sec')}s | Coût = {msg.get('cout_total')}"
            )
            self._embaucher_et_assigner_trader()

        # 2. Alerte du Ship s'il reste du cargo à bord (quota 75% atteint)
        elif msg_type == "station_pleine":
            self.vaisseau_revenu = True
            self.demande_vidage_ship = msg.get("ship_id")
            self.quantite_a_liberer = msg.get("total_restant", 0)
            self.log(
                f"Alerte reçue du Ship {self.demande_vidage_ship} : "
                f"libération de {self.quantite_a_liberer} unités requise."
            )

        # 3. Notification de dépôt de ressources : vente immédiate sans attendre la boucle
        elif msg_type == "cargo_depose":
            self.vaisseau_revenu = True
            self._embaucher_et_assigner_trader()
            if getattr(self, "trader_embauche", False):
                station = self.sdk.get_station_status(self.station_id)
                sta_res = station.get("cargo", {}).get("resources", {})
                for res_name, qte in sta_res.items():
                    if res_name not in ("fuel", "hull") and qte > 0:
                        self.sdk.sell_resource(self.station_id, res_name, qte)
                        self.log(f"Vente immédiate : {qte} {res_name} vendus !")


    # Boucle principale du Trader
    def loop(self):
        station = self.sdk.get_station_status(self.station_id)
        sta_cargo = station.get("cargo", {})
        sta_cap = sta_cargo.get("capacity", 0)
        sta_res = sta_cargo.get("resources", {})

        if sta_cap <= 0:
            return 2

        limite_stock_75 = int(sta_cap * 0.75)

        ressources_vendables = {
            res: qte
            for res, qte in sta_res.items()
            if res not in ("fuel", "hull") and qte > 0
        }
        stock_actuel_hors_fuel = sum(v for k, v in sta_res.items() if k != "fuel")

        # Tant que le vaisseau n'a pas fait son 1er aller-retour (pas de bilan reçu et rien déchargé), on attend
        if not self.vaisseau_revenu and not ressources_vendables:
            return 2

        # Dès le 1er retour du vaisseau, on embauche le Trader s'il n'est pas encore en poste
        self.vaisseau_revenu = True
        self._embaucher_et_assigner_trader()

        # Sécurité : on ne peut vendre sur le marché que si un Trader est bien assigné en station
        if not self.sdk.station_has_trader(self.station_id):
            return 2

        # --- CAS 1 : Urgence ("station_pleine") envoyée par le vaisseau ---
        if self.demande_vidage_ship is not None:
            place_dispo = max(0, limite_stock_75 - stock_actuel_hors_fuel)
            a_vendre = max(0, self.quantite_a_liberer - place_dispo)

            if a_vendre > 0 and ressources_vendables:
                for res_name, qte in ressources_vendables.items():
                    if a_vendre <= 0:
                        break
                    vente = min(qte, a_vendre)
                    if vente > 0:
                        self.sdk.sell_resource(self.station_id, res_name, vente)
                        self.log(f"Vente d'urgence de {vente} {res_name} pour libérer de la place au vaisseau.")
                        a_vendre -= vente

            self.msg.put(
                type="place_liberee",
                ship_id=self.demande_vidage_ship
            )
            self.log(f"Notification 'place_liberee' envoyée au Ship {self.demande_vidage_ship}.")
            self.demande_vidage_ship = None
            self.quantite_a_liberer = 0
            return 1

        # --- CAS 2 : Vente de routine dès que le vaisseau dépose des ressources ---
        if ressources_vendables:
            for res_name, qte in ressources_vendables.items():
                if qte > 0:
                    self.sdk.sell_resource(self.station_id, res_name, qte)
                    self.log(f"Vente de routine : {qte} {res_name} vendus sur le marché.")

        return 2

