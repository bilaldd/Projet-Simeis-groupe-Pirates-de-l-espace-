import time
from game import GameActor

class Ship(GameActor):
    def __init__(self, sdk, player_id, station_id, ship_id, msg):
        GameActor.__init__(self, msg)
        self.player_id = player_id
        self.station_id = station_id
        self.ship_id = ship_id
        self.sdk = sdk
        self.alive = True

    def init(self):
        self.log("Init ship")

    def handle_message(self, src, msg):
        super().handle_message(src, msg)  # LAISSEZ ÇA ICI SVP

        if not isinstance(msg, dict):
            return

        msg_type = msg.get("type")

        # 1. Réponse du Trader ("place_liberee")
        if msg_type == "place_liberee":
            if msg.get("ship_id") in [self.ship_id, None]:
                self.place_liberee = True
                self.attente_trader = False
                self.log("Le Trader a libéré de la place en station !")

        # 2. Réponse de l'Upgrader ("ship_can_depart")
        elif msg_type == "ship_can_depart":
            if msg.get("ship_id") == self.ship_id or msg.get("cible") == self.msg.src:
                self.go_upgrader = True
                self.attente_upgrader = False
                self.log("L'Upgrader a envoyé 'ship_can_depart' : prêt au décollage !")

    def loop(self):
        # 1. ÉTAT ET SURVEILLANCE
        ship = self.sdk.get_ship_status(self.ship_id)
        station = self.sdk.get_station_status(self.station_id)
        station_pos = station["position"]
        at_station = all(abs(a - b) < 1.0 for a, b in zip(ship["position"], station_pos))

        # Si le vaisseau est en train de miner, on vérifie si la soute est pleine
        if ship["state"] == "Extracting":
            cargo_used = sum(ship.get("cargo", {}).get("resources", {}).values())
            cargo_cap = ship.get("cargo_capacity", 1)
            if cargo_used >= cargo_cap:
                self.sdk.stop_extraction(self.ship_id)
                self.log("Soute pleine : arrêt de l'extraction !")
                return 0.5
            return 2

        if ship["state"] != "Idle":
            return 1

        # =====================================================================
        # 2. À LA STATION
        # =====================================================================
        if at_station:
            # --- 0. BILAN FIN DE BOUCLE (Si le vaisseau revient d'une mission) ---
            if getattr(self, "en_mission", False):
                maintenant = time.time()
                temps_boucle = round(maintenant - getattr(self, "depart_time", maintenant), 2)

                prices = self.sdk.get_market_prices()
                prix_fuel = float(prices.get("fuel", 1))
                prix_hull = float(prices.get("hull", 1))

                fuel_conso = max(0.0, getattr(self, "fuel_depart", ship["fuel_tank"]) - ship["fuel_tank"])
                hull_abime = max(0.0, ship.get("hull_decay", 0) - getattr(self, "hull_depart", 0))

                cout_fuel = fuel_conso * prix_fuel
                cout_hull = hull_abime * prix_hull

                all_wages = self.sdk.get_all_wages()
                wages_ship_sec = float(self.sdk.get_ship_wages_cost(self.ship_id))
                wages_trader_sec = sum(
                    float(info["wage"])
                    for info in all_wages.values()
                    if isinstance(info, dict)
                    and info.get("crew_type") == "trader"
                    and info.get("assigned_id") == self.station_id
                )

                cout_salaires = (wages_ship_sec + wages_trader_sec) * temps_boucle

                argent_actuel = float(self.sdk.get_player_status()["money"])
                variation_solde = round(argent_actuel - getattr(self, "argent_depart", argent_actuel), 2)
                cout_total = round(cout_fuel + cout_hull + cout_salaires, 2)

                self.log(
                    f"Fin de boucle : {temps_boucle}s | Coût = {cout_total} "
                    f"(Fuel: {round(cout_fuel, 2)}, Coque: {round(cout_hull, 2)}, "
                    f"Salaires: {round(cout_salaires, 2)}) | Variation solde: {variation_solde}"
                )

                self.msg.put(
                    type="bilan_boucle",
                    ship_id=self.ship_id,
                    temps_sec=temps_boucle,
                    cout_total=cout_total,
                    variation_solde=variation_solde,
                    details={
                        "fuel": round(cout_fuel, 2),
                        "coque": round(cout_hull, 2),
                        "salaires": round(cout_salaires, 2)
                    }
                )
                self.en_mission = False

            # --- A. RÉPARATION DIRECTE ---
            if ship.get("hull_decay", 0) > 0:
                self.sdk.buy_hull_for_repair(self.station_id, self.ship_id)
                self.sdk.repair_ship(self.station_id, self.ship_id)

            # --- B. CARBURANT + 1% BONUS STATION (max 15% de la station) ---
            if ship["fuel_tank"] < ship["fuel_tank_capacity"]:
                self.sdk.buy_fuel_for_refuel(self.station_id, self.ship_id)
                self.sdk.refuel_ship(self.station_id, self.ship_id)

                station = self.sdk.get_station_status(self.station_id)
                sta_cargo = station.get("cargo", {})
                sta_cap = sta_cargo.get("capacity", 0)
                fuel_actuel_sta = sta_cargo.get("resources", {}).get("fuel", 0)
                limite_fuel_sta = int(sta_cap * 0.15)

                if sta_cap > 0 and fuel_actuel_sta < limite_fuel_sta:
                    bonus_1_pourcent = max(1, int(sta_cap * 0.01))
                    a_acheter = min(bonus_1_pourcent, limite_fuel_sta - fuel_actuel_sta)
                    if a_acheter > 0:
                        self.sdk.buy_resource(self.station_id, "fuel", a_acheter)
                        self.log(f"+{a_acheter} fuel ajouté en réserve station ({fuel_actuel_sta + a_acheter}/{limite_fuel_sta})")

            # --- C. DÉCHARGEMENT DU CARGO (75% stock / 15% fuel / 10% vide) ---
            ship = self.sdk.get_ship_status(self.ship_id)
            ship_res = ship.get("cargo", {}).get("resources", {})
            ressources_a_vider = {k: v for k, v in ship_res.items() if v > 0}

            if ressources_a_vider:
                station = self.sdk.get_station_status(self.station_id)
                sta_cargo = station.get("cargo", {})
                sta_cap = sta_cargo.get("capacity", 0)
                sta_res = sta_cargo.get("resources", {})

                stock_actuel_hors_fuel = sum(v for k, v in sta_res.items() if k != "fuel")
                limite_stock_75 = int(sta_cap * 0.75)
                place_dispo_stock = max(0, limite_stock_75 - stock_actuel_hors_fuel)

                for res_name, qte in ressources_a_vider.items():
                    if place_dispo_stock <= 0:
                        break
                    depot = min(qte, place_dispo_stock)
                    if depot > 0:
                        self.sdk.unload(self.station_id, self.ship_id, res_name, depot)
                        place_dispo_stock -= depot

                ship = self.sdk.get_ship_status(self.ship_id)
                cargo_restant = {k: v for k, v in ship.get("cargo", {}).get("resources", {}).items() if v > 0}

                if cargo_restant:
                    if not getattr(self, "place_liberee", False):
                        if not getattr(self, "attente_trader", False):
                            self.msg.put(
                                type="station_pleine",
                                ship_id=self.ship_id,
                                cargo_restant=cargo_restant,
                                total_restant=sum(cargo_restant.values())
                            )
                            self.attente_trader = True
                            self.log(f"Cargo restant ({cargo_restant}) : alerte envoyée au Trader.")
                        return 1
                    else:
                        self.place_liberee = False
                        return 0.5

            # --- D. AFFECTATION (ET EMBAUCHE SI MANQUANT) DE L'ÉQUIPAGE ---
            station = self.sdk.get_station_status(self.station_id)
            crew_station = station.get("crew", {})
            modules_ship = ship.get("modules", {})

            # 1. Assigner l'équipage déjà présent en station
            for crew_id, infos in crew_station.items():
                m_type = infos.get("member_type", "").lower()
                if m_type == "pilot":
                    try:
                        self.sdk.assign_crew_to_ship(self.station_id, self.ship_id, crew_id, "pilot")
                    except Exception:
                        pass
                elif m_type == "operator":
                    for mod_id in modules_ship:
                        try:
                            self.sdk.assign_crew_to_ship(self.station_id, self.ship_id, crew_id, mod_id)
                            break
                        except Exception:
                            continue

            # 2. Vérifier si le vaisseau a maintenant une vitesse (un pilote)
            ship = self.sdk.get_ship_status(self.ship_id)
            speed = float(ship.get("stats", {}).get("speed", 0) or 0)

            if speed <= 0:
                try:
                    # Aucun pilote en station -> on en embauche un et on l'assigne !
                    pilote = self.sdk.hire_crew(self.station_id, "pilot")
                    self.sdk.assign_crew_to_ship(self.station_id, self.ship_id, pilote["id"], "pilot")
                    self.log(f"Pilote {pilote['id']} embauché et assigné au vaisseau !")

                    # Si le vaisseau a des modules (ex: laser de minage), on embauche aussi un opérateur
                    for mod_id in ship.get("modules", {}):
                        try:
                            op = self.sdk.hire_crew(self.station_id, "operator")
                            self.sdk.assign_crew_to_ship(self.station_id, self.ship_id, op["id"], mod_id)
                            self.log(f"Opérateur {op['id']} embauché et assigné au module {mod_id} !")
                        except Exception:
                            pass
                    return 0.5  # On relance la boucle immédiatement pour décoller
                except Exception as e:
                    self.log(f"Impossible d'embaucher un pilote ({e})")
                    return 2


            if speed <= 0:
                self.log("Attente d'un pilote actif : vitesse du vaisseau = 0")
                return 2

            # --- E. DEMANDE D'UPGRADE ET DU "GO" À L'UPGRADER ---

            if not getattr(self, "go_upgrader", False):
                if not getattr(self, "attente_upgrader", False):
                    # Construction de la liste `priorities` attendue par Upgrader._select_safe_ship
                    # Triée du meilleur vaisseau (plus haut rang) au moins cher
                    shop_ships = self.sdk.shop_list_ship(self.station_id)
                    priorities = [
                        {
                            "kind": "ship",
                            "id": s["id"],
                            "level": s.get("reactor_rank", 0)
                        }
                        for s in reversed(shop_ships)
                    ]

                    self.msg.put(
                        type="upgrade_request",
                        cible="upgrader",
                                                ship_id=self.ship_id,
                        station_id=self.station_id,
                        priorities=priorities
                    )
                    self.attente_upgrader = True
                    self.log("Vaisseau prêt : 'upgrade_request' envoyée à l'Upgrader...")
                return 1

            # --- F. NAVIGATION PRÉDICTIVE & TOP DÉPART CHRONO ---
            ship = self.sdk.get_ship_status(self.ship_id)
            planetes = self.sdk.scan_planets(self.station_id)
            if not planetes:
                return 2

            cible_pos = planetes[0]["position"]
            cargo_used = sum(ship.get("cargo", {}).get("resources", {}).values())
            cargo_cap = ship.get("cargo_capacity", 1)
            cargo_perc = (cargo_used / cargo_cap) * 100 if cargo_cap > 0 else 0

            # Calcul exact aller (à vide) + retour (chargé à 100%) comme dans Upgrader
            cout_aller = self.sdk.compute_travel_cost(station_pos, cible_pos, ship["stats"], cargo_perc)
            cout_retour = self.sdk.compute_travel_cost(cible_pos, station_pos, ship["stats"], 100)
            fuel_necessaire = float(cout_aller["fuel_consumption"]) + float(cout_retour["fuel_consumption"])

            if ship["fuel_tank"] >= fuel_necessaire * 1.1:
                self.go_upgrader = False

                self.en_mission = True
                self.depart_time = time.time()
                self.argent_depart = float(self.sdk.get_player_status()["money"])
                self.fuel_depart = ship["fuel_tank"]
                self.hull_depart = ship.get("hull_decay", 0)

                costs = self.sdk.travel(self.ship_id, cible_pos, wait_end=False)
                self.msg.put(ship_message="En route vers la planète")
                return max(1, float(costs["duration"]))
            else:
                self.log("Carburant insuffisant pour l'aller-retour")
                return 2

        # =====================================================================
        # 3. DANS L'ESPACE (Sur la planète ou en transit)
        # =====================================================================
        else:
            planetes = self.sdk.scan_planets(self.station_id)
            cible_pos = planetes[0]["position"]
            at_planet = all(abs(a - b) < 1.0 for a, b in zip(ship["position"], cible_pos))

            cargo_used = sum(ship.get("cargo", {}).get("resources", {}).values())
            cargo_cap = ship.get("cargo_capacity", 1)

            if at_planet and cargo_used < cargo_cap:
                self.sdk.start_extraction(self.ship_id)
                self.log("Extraction lancée sur la planète...")
                return 2

            costs = self.sdk.travel(self.ship_id, station_pos, wait_end=False)
            self.msg.put(ship_message="Retour à la station")
            return max(1, float(costs["duration"]))

def acheter_premier_vaisseau(sdk, player_id, station_id, poste):
    all_ships = sdk.shop_list_ship(station_id)
    ship_id = all_ships[0]["id"]
    res = sdk.buy_ship(station_id, ship_id)
    # Le serveur renvoie l'ID réel de l'instance du vaisseau acheté
    real_ship_id = res.get("shipId") or res.get("id") or ship_id
    return Ship(sdk, player_id, station_id, real_ship_id, poste.new(f"ship-{real_ship_id}"))


