import time
from game import GameActor

class DavyJones(GameActor):
    def __init__(self, sdk, player_id, msg):
        GameActor.__init__(self, msg)
        self.sdk = sdk
        self.player_id = player_id
        self.alive = True
        self.dernier_accord = 0

    def init(self):
        self.log("Davy Jones veille sur le trésor...")

    def handle_message(self, src, msg):
        super().handle_message(src, msg)

        if not isinstance(msg, dict):
            return

        # On vérifie que c'est bien une demande de budget adressée à Davy Jones
        if msg.get("type") == "demande_budget" and msg.get("cible") in (None, "davy-jones"):
            demandeur = msg.get("demandeur", src)  # "ship", "trader" ou "upgrader"
            motif = msg.get("motif")               # "fuel", "repair", "trade", "upgrade"...
            maintenant = time.time()

            # Anti-conflit : évite de valider deux achats lourds à la même milliseconde
            if motif not in ["fuel", "repair"] and (maintenant - self.dernier_accord) < 1.5:
                self._repondre(demandeur, msg.get("ship_id"), motif, "non")
                return

            argent = float(self.sdk.get_player_status()["money"])

            # Règles de priorité pour éviter la faillite :
            if motif in ["fuel", "repair"]:
                decision = "oui" if argent > 100 else "non"
            elif demandeur == "trader":
                decision = "oui" if argent > 300 else "non"
            else:
                # Pour l'Upgrader (qui a déjà vérifié le prix + aller-retour),
                # on garde une réserve de sécurité minimale de 500 crédits
                decision = "oui" if argent > 500 else "non"

            if decision == "oui":
                self.dernier_accord = maintenant

            self.log(f"Demande de {demandeur} ({motif}) -> {decision.upper()} (Solde: {round(argent, 2)})")
            self._repondre(demandeur, msg.get("ship_id"), motif, decision)

    def _repondre(self, cible, ship_id, motif, decision):
        self.msg.put(
            type="reponse_budget",
            cible=cible,
            ship_id=ship_id,
            motif=motif,
            reponse=decision  # "oui" ou "non"
        )

    def loop(self):
        return 5
