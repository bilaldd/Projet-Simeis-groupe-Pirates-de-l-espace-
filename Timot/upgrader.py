from game import GameActor

class Upgrader(GameActor):
    def __init__(self, sdk, player_id, msg):
        super().__init__(msg)
        self.player_id = player_id
        self.sdk = sdk
        self.pending_upgrades = {}
        self.dernier_bilan = None

    def init(self):
        self.log("Init upgrader")

    def handle_message(self, src, msg):
        super().handle_message(src, msg)
        if not isinstance(msg, dict):
            return

        target = msg.get("cible")
        if target not in (None, "upgrader"):
            return

        if msg.get("type") == "upgrade_request":
            self._handle_upgrade_request(src, msg)
        elif msg.get("type") == "reponse_budget":
            self._handle_budget_response(msg)
        elif msg.get("type") == "bilan_boucle":
            self.dernier_bilan = msg
            self.log(f"Bilan reçu du Ship {msg.get('ship_id')} : {msg.get('temps_sec')}s | Coût = {msg.get('cout_total')}")

    def _handle_upgrade_request(self, src, msg):
        ship_id = msg.get("ship_id")
        station_id = msg.get("station_id")

        if ship_id is None or station_id is None:
            self.log("Demande d'upgrade invalide")
            return

        nb_vaisseaux = len(self.sdk.get_player_status().get("ships", []))
        if nb_vaisseaux >= 3:
            self._authorize_departure(src, ship_id)
            return

        selected, round_trip = self._select_safe_ship(
            station_id,
            ship_id,
            msg.get("priorities", []),
        )
        if selected is None:
            self.log("Aucun achat sûr : réserve aller-retour insuffisante")
            self._authorize_departure(src, ship_id)
            return

        self.pending_upgrades[ship_id] = {
            "station_id": station_id,
            "ship": selected,
            "round_trip": round_trip,
            "requester": src,
        }
        self.msg.put(
            type="demande_budget",
            cible="davy-jones",
            demandeur="upgrader",
            motif="upgrade",
            ship_id=ship_id,
        )

    def _handle_budget_response(self, msg):
        if msg.get("motif") != "upgrade":
            return

        ship_id = msg.get("ship_id")
        pending = self.pending_upgrades.pop(ship_id, None)
        if pending is None:
            return

        if msg.get("reponse") == "oui":
            selected = pending["ship"]
            res = self.sdk.buy_ship(pending["station_id"], selected["id"])

            new_ship_id = res.get("shipId") or res.get("id")
            if new_ship_id:
                self.msg.declare_new_ship(pending["station_id"], new_ship_id)

            self.log(f"Achat du ship {selected['id']} validé et thread lancé")
        else:
            self.log("Achat refusé par Davy Jones")

        self._authorize_departure(pending["requester"], ship_id)

    def _authorize_departure(self, target, ship_id):
        self.msg.put(
            type="ship_can_depart",
            cible=target,
            ship_id=ship_id,
        )

    def _select_safe_ship(self, station_id, ship_id, priorities):
        round_trip = self._round_trip_cost(station_id, ship_id)
        available_ships = {
            ship["id"]: ship
            for ship in self.sdk.shop_list_ship(station_id)
        }
        candidates = []

        for priority in priorities:
            if priority.get("kind") != "ship":
                continue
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

        first = candidates[0]
        if self._is_affordable(first, round_trip):
            return first, round_trip

        for candidate in candidates[1:]:
            if (
                candidate["level"] < first["level"]
                and candidate["price"] < first["price"]
                and self._is_affordable(candidate, round_trip)
            ):
                return candidate, round_trip

        return None, round_trip

    def _round_trip_cost(self, station_id, ship_id):
        station = self.sdk.get_station_status(station_id)
        ship = self.sdk.get_ship_status(ship_id)
        planets = self.sdk.scan_planets(station_id)
        if not planets:
            raise ValueError("Aucune planète disponible pour calculer l'aller-retour")

        outward = self._navigation_cost(
            station["position"],
            planets[0]["position"],
            ship["stats"],
            0,
        )
        homeward = self._navigation_cost(
            planets[0]["position"],
            station["position"],
            ship["stats"],
            100,
        )
        duration = outward["duration"] + homeward["duration"]
        fuel = outward["fuel_consumption"] + homeward["fuel_consumption"]

        return {
            "duration": duration,
            "fuel": fuel,
            "fuel_cost": fuel * float(self.sdk.get_market_prices()["fuel"]),
            "wages": self._total_wages_per_second() * duration,
        }

    def _navigation_cost(self, origin, destination, ship_stats, cargo_usage_perc):
        costs = self.sdk.compute_travel_cost(
            origin,
            destination,
            ship_stats,
            cargo_usage_perc,
        )
        duration = costs.get("duration") or costs.get("time")
        if duration is None:
            from sdk import get_dist
            speed = float(ship_stats.get("speed", 1) or 1)
            duration = get_dist(origin, destination) / speed

        fuel_conso = costs.get("fuel_consumption") or costs.get("fuel") or 0

        return {
            "duration": float(duration),
            "fuel_consumption": float(fuel_conso),
        }

    def _total_wages_per_second(self):
        return sum(
            float(member["wage"])
            for member in self.sdk.get_all_wages().values()
            if "wage" in member
        )

    def _is_affordable(self, candidate, round_trip):
        money = float(self.sdk.get_player_status()["money"])
        required = candidate["price"] + round_trip["fuel_cost"] + round_trip["wages"] + 500
        return money >= required

    def loop(self):
        return 5
