import os
import sys
import math
import time
import json
import string
import urllib.request

class SimeisError(Exception):
    pass

def get_dist(a, b):
    return math.sqrt(((a[0]-b[0]) ** 2) + ((a[1]-b[1]) ** 2) + ((a[2]-b[2]) ** 2))

# Check if types are present in the list
def check_has(alld, key, *req):
    alltypes = [c[key] for c in alld.values()]
    return all([k in alltypes for k in req])

class SimeisSDK:
    def __init__(self, username, ip, port, debug=False):
        self.url = f"http://{ip}:{port}"
        self.debug = debug
        assert self.api("/ping")["ping"] == "pong"
        self.setup_player(username)
        self.game_config = self.get_game_config()

    def config(self, key):
        val = self.game_config
        for k in key.split("."):
            val = val[k]
        return val

    def api(self, path, method="GET", timeout=5, body=None, **qry):
        if self.debug:
            print(method, path)

        tail = ""
        if len(qry) > 0:
            tail += "?"
            tail += "&".join([
                "{}={}".format(k, urllib.parse.quote(v)) for k, v in qry.items()
            ])

        qry = f"{self.url}{path}{tail}"

        hdr = {}
        if hasattr(self, "player"):
            hdr["Simeis-Key"] = self.player["key"]
        req = urllib.request.Request(qry, headers=hdr, method=method)
        if body is not None:
            req.data = json.dumps(body).encode()
            req.add_header("Content-Type", "application/json")

        reply = urllib.request.urlopen(req, timeout=timeout)

        data = json.loads(reply.read().decode())
        err = data.pop("error")
        if err != "ok":
            raise SimeisError(err)

        return data

    def get(self, *args, **kwargs):
        return self.api(*args, method="GET", **kwargs)

    def post(self, *args, body=None, **kwargs):
        return self.api(*args, method="POST", body=body, **kwargs)
        
    # If we have a file containing the player ID and key, use it
    # If not, create a new player
    # If the player has lost, print an error message
    def setup_player(self, username, force_register=False):
        # Sanitize the username, remove any symbols
        username = "".join([c for c in username if c in string.ascii_letters + string.digits]).lower()

        # If we don't have any existing account
        if force_register or not os.path.isfile(f"./{username}.json"):
            player = self.post(f"/player/new/{username}")
            with open(f"./{username}.json", "w") as f:
                json.dump(player, f, indent=2)       
            self.player = player

        # If an account already exists
        else:
            with open(f"./{username}.json", "r") as f:
                self.player = json.load(f)

        # Try to get the profile
        try:
            id = self.player["playerId"]
            player = self.get(f"/player/{id}")

        # If we fail, that must be that the player doesn't exist on the server
        except SimeisError:
            # And so we retry but forcing to register a new account
            return self.setup_player(username, force_register=True)

        # If the player already failed, we must reset the server
        # Or recreate an account with a new nickname
        if player["money"] <= 0.0:
            print("!!! Player already lost, please restart the server to reset the game")
            sys.exit(0)

    def ping(self):
        return self.get("/ping")

    def get_player_status(self):
        id = str(self.player["playerId"])
        return self.get(f"/player/{id}")

    def get_ship_status(self, ship_id):
        return self.get(f"/ship/{ship_id}")

    def get_station_status(self, sta):
        return self.get(f"/station/{sta}")

    def shop_list_modules(self, sta):
        return self.get(f"/station/{sta}/shop/modules")

    def shop_list_ship(self, sta):
        all = self.get(f"/station/{sta}/shipyard/list")["ships"]
        return sorted(all, key = lambda ship: ship["price"])

    def buy_ship(self, sta, shipid):
        return self.post(f"/station/{sta}/shipyard/buy/{shipid}")

    def buy_module_on_ship(self, sta, shipid, modtype):
        return self.post(f"/station/{sta}/shop/modules/{shipid}/buy/{modtype}")

    def hire_crew(self, sta, crewtype):
        return self.post(f"/station/{sta}/crew/hire/{crewtype.lower()}")

    def fire_crew(self, sta, crew_id):
        return self.post(f"/station/{sta}/crew/fire/{crew_id}")

    def assign_crew_to_ship(self, sta, shipid, operator_id, role):
        return self.post(f"/station/{sta}/crew/assign/{operator_id}/ship/{shipid}/{role}")

    def station_has_trader(self, sta):
        station = self.get(f"/station/{sta}")
        return check_has(station["crew"], "member_type", "Trader")

    def assign_trader_to_station(self, sta, trader_id):
        return self.post(f"/station/{sta}/crew/assign/{trader_id}/trading")

    def compute_travel_cost(self, origin, destination, ship_stats, cargo_usage_perc):
        return self.post("/calc/navigation", body={
            "origin": origin,
            "dest": destination,
            "ship_stats":  ship_stats,
            "cargo_usage_perc": cargo_usage_perc,
        })

    def travel(self, ship_id, position, wait_end=True):
        x, y, z = position
        costs = self.post(f"/ship/{ship_id}/navigate", body={"x": x, "y": y, "z": z})
        if wait_end:
            time.sleep(costs["duration"])
            self.wait_until_ship_idle(ship_id)
        return costs

    def stop_travel(self, ship_id):
        return self.post(f"/ship/{ship_id}/navigation/stop")

    def wait_until_ship_idle(self, ship_id, ts=0.2):
        ship = self.get(f"/ship/{ship_id}")
        while ship["state"] != "Idle":
            time.sleep(ts)
            ship = self.get(f"/ship/{ship_id}")

    def buy_hull_for_repair(self, sta, ship_id):
        ship = self.get(f"/ship/{ship_id}")
        req = int(ship["hull_decay"])
        # Pas besoin
        if req == 0:
            return None

        cargo = self.get(f"/station/{sta}")["cargo"]
        if "hull" not in cargo["resources"]:
            cargo["resources"]["hull"] = 0

        if cargo["resources"]["hull"] < req:
            need = req - cargo["resources"]["hull"]
            return self.post(f"/market/{sta}/buy/hull/{need}")
        return None

    def repair_ship(self, sta, ship_id):
        ship = self.get(f"/ship/{ship_id}")
        req = int(ship["hull_decay"])

        # Pas besoin
        if req == 0:
            return None

        cargo = self.get(f"/station/{sta}")["cargo"]
        if "hull" not in cargo["resources"]:
            cargo["resources"]["hull"] = 0

        if cargo["resources"]["hull"] > 0:
            return self.post(f"/station/{sta}/repair/{ship_id}")

        return None

    def buy_fuel_for_refuel(self, sta, ship_id):
        ship = self.get(f"/ship/{ship_id}")
        req = int(ship["fuel_tank_capacity"] - ship["fuel_tank"])

        # Pas besoin
        if req == 0:
            return

        cargo = self.get(f"/station/{sta}")["cargo"]
        if "fuel" not in cargo["resources"]:
            cargo["resources"]["fuel"] = 0

        if cargo["resources"]["fuel"] < req:
            need = req - cargo["resources"]["fuel"]
            return self.post(f"/market/{sta}/buy/fuel/{need}")
        return None

    def refuel_ship(self, sta, ship_id):
        ship = self.get(f"/ship/{ship_id}")
        req = int(ship["fuel_tank_capacity"] - ship["fuel_tank"])

        # Pas besoin
        if req == 0:
            return

        cargo = self.get(f"/station/{sta}")["cargo"]
        if "fuel" not in cargo["resources"]:
            cargo["resources"]["fuel"] = 0        

        if cargo["resources"]["fuel"] > 0:
            return self.post(f"/station/{sta}/refuel/{ship_id}")
        return None

    def scan_planets(self, sta):
        station = self.get(f"/station/{sta}")
        planets = self.post(f"/station/{sta}/scan")["planets"]
        return  sorted(planets,
            key=lambda pla: get_dist(station["position"], pla["position"])
        )

    def start_extraction(self, ship_id):
        return self.post(f"/ship/{ship_id}/extraction/start")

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

        # 2. Réponse de l'Upgrader ("go_depart")
        elif msg_type == "go_depart":
            if msg.get("ship_id") in [self.ship_id, None]:
                self.go_upgrader = True
                self.attente_upgrader = False
                self.log("L'Upgrader a donné le GO pour repartir !")

    def loop(self):
        # 1. ÉTAT ET SURVEILLANCE
        ship = self.sdk.get_ship_status(self.ship_id)
        station = self.sdk.get_station_status(self.station_id)
        station_pos = station["position"]
        at_station = all(abs(a - b) < 1.0 for a, b in zip(ship["position"], station_pos))

        # Si le vaisseau est en train de miner, on vérifie si la soute est pleine pour arrêter l'extraction
        if ship["state"] == "Extracting":
            cargo_used = sum(ship.get("cargo", {}).get("resources", {}).values())
            cargo_cap = ship.get("cargo_capacity", 1)
            if cargo_used >= cargo_cap:
                self.sdk.stop_extraction(self.ship_id)
                self.log("Soute pleine : arrêt de l'extraction !")
                return 0.5
            return 2

        # Si le vaisseau est en trajet (ou autre état occupé), on attend 1s sans bloquer les messages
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

                # Prix officiels via get_market_prices()
                prices = self.sdk.get_market_prices()
                prix_fuel = prices.get("fuel", {}).get("buy", 1)
                prix_hull = prices.get("hull", {}).get("buy", 1)

                # Consommation réelle de fuel et dégradation de la coque
                fuel_conso = max(0.0, getattr(self, "fuel_depart", ship["fuel_tank"]) - ship["fuel_tank"])
                hull_abime = max(0.0, ship.get("hull_decay", 0) - getattr(self, "hull_depart", 0))

                cout_fuel = fuel_conso * prix_fuel
                cout_hull = hull_abime * prix_hull

                # Salaires officiels par seconde via le SDK (Vaisseau + Station/Trader)
                wages_ship = self.sdk.get_ship_wages_cost(self.ship_id)
                sta_wages_data = self.sdk.get_station_wages(self.station_id)
                wages_sta = sta_wages_data.get("wages", 0) if isinstance(sta_wages_data, dict) else sta_wages_data
                cout_salaires = (wages_ship + wages_sta) * temps_boucle

                cout_total = round(cout_fuel + cout_hull + cout_salaires, 2)

                self.log(
                    f"Fin de boucle : {temps_boucle}s | Coût = {cout_total} "
                    f"(Fuel: {round(cout_fuel, 2)}, Coque: {round(cout_hull, 2)}, Salaires: {round(cout_salaires, 2)})"
                )

                # Envoi du bilan au Trader et à l'Upgrader
                self.msg.put(
                    type="bilan_boucle",
                    ship_id=self.ship_id,
                    temps_sec=temps_boucle,
                    cout_total=cout_total,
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

            # --- B. CARBURANT + 1% BONUS STATION (plafonné à 15% de la station) ---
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

            # --- D. AFFECTATION DE L'ÉQUIPAGE DISPONIBLE EN STATION ---
            station = self.sdk.get_station_status(self.station_id)
            crew_station = station.get("crew", {})
            modules_ship = ship.get("modules", {})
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

            # --- E. DEMANDE DU "GO" À L'UPGRADER AVANT DE REPARTIR ---
            if not getattr(self, "go_upgrader", False):
                if not getattr(self, "attente_upgrader", False):
                    self.msg.put(
                        type="pret_depart",
                        ship_id=self.ship_id
                    )
                    self.attente_upgrader = True
                    self.log("Vaisseau prêt : demande du GO envoyée à l'Upgrader...")
                return 1

            # --- F. NAVIGATION PRÉDICTIVE & TOP DÉPART CHRONO ---
            ship = self.sdk.get_ship_status(self.ship_id)
            planetes = self.sdk.scan_planets(self.station_id)
            if not planetes:
                return 2

            cible_pos = planetes[0]["position"]
            cargo_used = sum(ship.get("cargo", {}).get("resources", {}).values())
            cargo_cap = ship.get("cargo_capacity", 1)
            cargo_perc = cargo_used / cargo_cap if cargo_cap > 0 else 0.0
                        cout = self.sdk.compute_travel_cost(station_pos, cible_pos, ship["stats"], cargo_perc)

            if ship["fuel_tank"] >= cout["fuel"] * 2.1:
                self.go_upgrader = False

                # Enregistrement des compteurs de départ pour le bilan de fin de boucle
                self.en_mission = True
                self.depart_time = time.time()
                self.fuel_depart = ship["fuel_tank"]
                self.hull_depart = ship.get("hull_decay", 0)

                costs = self.sdk.travel(self.ship_id, cible_pos, wait_end=False)
                self.msg.put(ship_message="En route vers la planète")
                return max(1, costs["duration"])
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

            # Si arrivé sur la planète et soute non pleine -> on lance l'extraction
            if at_planet and cargo_used < cargo_cap:
                self.sdk.start_extraction(self.ship_id)
                self.log("Extraction lancée sur la planète...")
                return 2

            # Sinon (soute pleine) -> retour à la station
            costs = self.sdk.travel(self.ship_id, station_pos, wait_end=False)
            self.msg.put(ship_message="Retour à la station")
            return max(1, costs["duration"])


def acheter_premier_vaisseau(sdk, player_id, station_id, poste):
    all_ships = sdk.shop_list_ship(station_id)
    ship_id = all_ships[0]["id"]
    sdk.buy_ship(station_id, ship_id)
    return Ship(sdk, player_id, station_id, ship_id, poste.new(f"ship-{ship_id}"))

