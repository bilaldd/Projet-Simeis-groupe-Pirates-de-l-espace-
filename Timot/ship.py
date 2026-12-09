from game import GameActor

class Ship(GameActor):
    def __init__(self, sdk, player_id, station_id, ship_id, msg):
        GameActor.__init__(self, msg)
        self.player_id = player_id
        self.station_id = station_id
        self.ship_id = ship_id
        self.sdk = sdk
        self.alive = True

    # Ici, j'initialise mon ship
    # Exécuté une seule fois
    def init(self):
        self.log("Init ship")      # Message à afficher dans les logs

    # Ici, je gère les messages envoyés par mes compatriotes
    def handle_message(self, src, msg):
        super().handle_message(src, msg)    # LAISSEZ ÇA ICI SVP

    # Ici, le code qui sera appelé en boucle
    # Retourne le nombre de secondes à attendre avant l'exécution
    # de la prochaine boucle
    def loop(self):
        # 1. ÉTAT ET SURVEILLANCE
        ship = self.sdk.get_ship_status(self.ship_id)

        # Si le vaisseau est en trajet ou occupé, on attend 1s sans bloquer les messages
        if ship["state"] != "Idle":
            return 1

        station = self.sdk.get_station_status(self.station_id)
        station_pos = station["position"]
        at_station = all(abs(a - b) < 1.0 for a, b in zip(ship["position"], station_pos))

        # 2. À LA STATION : Entretien, Équipage & Préparation au départ
        if at_station:
            # --- A. ENTRETIEN (Réparation & Carburant) ---
            if ship.get("hull_decay", 0) > 0:
                self.sdk.buy_hull_for_repair(self.station_id, self.ship_id)
                self.sdk.repair_ship(self.station_id, self.ship_id)

            if ship["fuel_tank"] < ship["fuel_tank_capacity"]:
                self.sdk.buy_fuel_for_refuel(self.station_id, self.ship_id)
                self.sdk.refuel_ship(self.station_id, self.ship_id)

            # --- B. AFFECTATION DE L'ÉQUIPAGE DISPONIBLE EN STATION ---
            # Si votre collègue a embauché du personnel en station, on le récupère
            crew_station = station.get("crew", {})
            modules_ship = ship.get("modules", {})

            for crew_id, infos in crew_station.items():
                m_type = infos.get("member_type", "").lower()

                # Si un pilote attend en station, on le met aux commandes
                if m_type == "pilot":
                    try:
                        self.sdk.assign_crew_to_ship(self.station_id, self.ship_id, crew_id, "pilot")
                        self.log(f"Pilote {crew_id} affecté au vaisseau")
                    except Exception:
                        pass

                # Si un opérateur attend en station, on l'affecte à l'ID d'un module du vaisseau
                elif m_type == "operator":
                    for mod_id in modules_ship:
                        try:
                            self.sdk.assign_crew_to_ship(self.station_id, self.ship_id, crew_id, mod_id)
                            self.log(f"Opérateur {crew_id} affecté au module {mod_id}")
                            break  # Opérateur affecté, on passe au membre d'équipage suivant
                        except Exception:
                            continue  # Ce module est déjà occupé, on teste le suivant

            # --- C. NAVIGATION PRÉDICTIVE ---
            ship = self.sdk.get_ship_status(self.ship_id)  # Rafraîchit les données après entretien/équipage
            planetes = self.sdk.scan_planets(self.station_id)
            if not planetes:
                return 2

            cible_pos = planetes[0]["position"]  # La planète la plus proche

            cargo_used = sum(ship.get("cargo", {}).get("resources", {}).values())
            cargo_cap = ship.get("cargo_capacity", 1)
            cargo_perc = cargo_used / cargo_cap if cargo_cap > 0 else 0.0

            cout = self.sdk.compute_travel_cost(station_pos, cible_pos, ship["stats"], cargo_perc)

            # On décolle uniquement si le plein couvre l'aller-retour (+10% de marge de sécurité)
            if ship["fuel_tank"] >= cout["fuel"] * 2.1:
                costs = self.sdk.travel(self.ship_id, cible_pos, wait_end=False)
                self.msg.put(ship_message="En route vers la planète")
                return max(1, costs["duration"])
            else:
                self.log("Carburant insuffisant pour l'aller-retour")
                return 2

        # 3. DANS L'ESPACE : Retour à la station
        else:
            costs = self.sdk.travel(self.ship_id, station_pos, wait_end=False)
            self.msg.put(ship_message="Retour à la station")
            return max(1, costs["duration"])

def acheter_premier_vaisseau(sdk, player_id, station_id, poste):
    all_ships = sdk.shop_list_ship(station_id)
    # Ordonnés du - cher au + cher
    # je prends le 1er prix
    ship_id = all_ships[0]["id"]
    sdk.buy_ship(station_id, ship_id)
    return Ship(sdk, player_id, station_id, ship_id, poste.new(f"ship-{ship_id}"))
