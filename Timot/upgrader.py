from game import GameActor


class Upgrader(GameActor):
    def __init__(self, sdk, player_id, msg):
        super().__init__(msg)
        self.player_id = player_id
        self.sdk = sdk
        self.pending_upgrades = {}

    def init(self):
        self.log("Init upgrader")

    def handle_message(self, src, msg):
        super().handle_message(src, msg)
        #Jusqu'ici tout va bien
        if not isinstance(msg, dict):
            return
        # si on envoie un message et que la personne n'est pas reconnu alors on ignore et continue
        target = msg.get("cible")
        if target not in (None, "upgrader"):
            return

        # ici on observe les deux types de request que l'on peut accepter
        # L'upgrade request venant du ship lorsqu'il arrive
        # et le response_budget venant du capitaine Davy Jones
        if msg.get("type") == "upgrade_request": 
            self._handle_upgrade_request(src, msg) 
        elif msg.get("type") == "reponse_budget": 
            self._handle_budget_response(msg)

        # Ici on fait la première réponse pour la request d'upgrade venant du ship
    def _handle_upgrade_request(self, src, msg): 
        ship_id = msg.get("ship_id")
        station_id = msg.get("station_id")
        speed_ship = float(msg.get("speed_ship", 0) or 0)

        
        # On verifie si le ship existe ou que la station existe car sinon rien ne fonctionne
        if ship_id is None or station_id is None:
            self.log("Demande d'upgrade invalide")
            return
        # On vérifie de faire le bon achat en appelant une fonction à la ligne 92
        selected, round_trip = self._select_safe_ship(
    station_id,
    ship_id,
    msg.get("priorities", []),
    speed_ship,
            )

        # Si le résultat est negatif et que les credits sont trop bas alors on préviens le ship de partir en ignorant l'upgrade
        if selected is None:
            self.log("Aucun achat sûr : réserve aller-retour insuffisante")
            self._authorize_departure(src, ship_id)
            return
        # Si un achat est disponible, on demande à Davy Jones si on peut faire l'achat qui est en attente
        self.pending_upgrades[ship_id] = {
            "station_id": station_id,
            "ship": selected,
            "round_trip": round_trip,
            "requester": src,
        } # demande à Davy Jones
        self.msg.put(
            type="demande_budget",
            cible="davy-jones",
            demandeur="upgrader",
            motif="upgrade",
            ship_id=ship_id,
        )
    # Face à sa réponse
    def _handle_budget_response(self, msg):
        if msg.get("motif") != "upgrade":
            return

        ship_id = msg.get("ship_id")
        pending = self.pending_upgrades.pop(ship_id, None)
        if pending is None:
            return
        # si il dit oui alors on confirme et si non alors on annule et on préviens le ship de partir
        if msg.get("reponse") == "oui":
            selected = pending["ship"]
            self.sdk.buy_ship(pending["station_id"], selected["id"])
            self.log(f"Achat du ship {selected['id']} validé")
        else:
            self.log("Achat refusé par Davy Jones")

        self._authorize_departure(pending["requester"], ship_id)
    # Fonction de demande de départ pour le ship
    def _authorize_departure(self, target, ship_id):
        self.msg.put(
            type="ship_can_depart",
            cible=target,
            ship_id=ship_id,
        )
    #Fonction de verification des upgrades disponibles dans l'ordre de priorité établit
    def _select_safe_ship(self, station_id, ship_id, priorities, speed_ship):
        round_trip = self._round_trip_cost(station_id, ship_id, speed_ship)
        available_ships = {
            ship["id"]: ship
            for ship in self.sdk.shop_list_ship(station_id)
        }
        candidates = []

        for priority in priorities:
            if priority.get("kind") != "ship":
                continue
            # Observe le ship disponible à l'upgrade
            shop_ship = available_ships.get(priority.get("id"))
            if shop_ship is None:
                continue
            
            candidates.append(
                {
                    "id": shop_ship["id"],
                    "level": priority.get(
                        "level", shop_ship.get("reactor_rank", 0)
                    ),
                    "price": float(shop_ship["price"]),
                }
            )

        if not candidates:
            return None, round_trip
         # teste si le premier choix est disponible
        first = candidates[0]
        if self._is_affordable(first, round_trip):
            return first, round_trip
        # Choisi une autre solution si besoin
        for candidate in candidates[1:]:
            if (
                candidate["level"] < first["level"]
                and candidate["price"] < first["price"]
                and self._is_affordable(candidate, round_trip)
            ):
                return candidate, round_trip

        return None, round_trip
    # Fonction de calcule du prix d'un aller-retour sur la première planète pour savoir si on peut se permettre d'acheter 
    def _round_trip_cost(self, station_id, ship_id, speed_ship):
        station = self.sdk.get_station_status(station_id)
        ship = self.sdk.get_ship_status(ship_id)
        ship_stats = dict(ship["stats"])
        ship_stats["speed"] = speed_ship
        planets = self.sdk.scan_planets(station_id)
        #Si il ne trouve pas de planète
        if not planets:
            raise ValueError("Aucune planète disponible pour calculer l'aller-retour")
        # On calcule en prennant les informations sur les distance et les stats du ship
        outward = self._navigation_cost(
            station["position"],
            planets[0]["position"],
            ship_stats,

            0,
        )
        homeward = self._navigation_cost(
            planets[0]["position"],
            station["position"],
            ship_stats,

            100,
        )# Le calcule du temps et fuel
        duration = outward["duration"] + homeward["duration"]
        fuel = outward["fuel_consumption"] + homeward["fuel_consumption"]

        return {
            "duration": duration,
            "fuel": fuel,
            "fuel_cost": fuel * float(self.sdk.get_market_prices()["fuel"]),
            "wages": self._total_wages_per_second() * duration,
        }
        #La fonction qui résume la consomation et les stats du ship
    def _navigation_cost(self, origin, destination, ship_stats, cargo_usage_perc):
        costs = self.sdk.compute_travel_cost(
            origin,
            destination,
            ship_stats,
            cargo_usage_perc,
        )
        return {
            "duration": float(costs["duration"]),
            "fuel_consumption": float(costs["fuel_consumption"]),
        }
        # Fonction du calcule des salaire de chaque membres
    def _total_wages_per_second(self):
        return sum(
            float(member["wage"])
            for member in self.sdk.get_all_wages().values()
            if "wage" in member
        )
        # Fonction de check du prix de chaque upgrade disponibles
    def _is_affordable(self, candidate, round_trip):
        money = float(self.sdk.get_player_status()["money"])
        required = candidate["price"] + round_trip["fuel_cost"] + round_trip["wages"]
        return money >= required
        # le loop passif pendant la réalisation de chaque fonction
    def loop(self):
        return 5
