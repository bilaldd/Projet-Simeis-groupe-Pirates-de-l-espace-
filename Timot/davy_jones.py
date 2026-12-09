from game import GameActor

class DavyJones(GameActor):
    def __init__(self, sdk, player_id, msg):
        GameActor.__init__(self, msg)
        self.sdk = sdk
        self.player_id = player_id
        self.alive = True

    def init(self):
        self.log("Davy Jones veille sur le trésor...")

    def handle_message(self, src, msg):
        super().handle_message(src, msg)

        # Davy Jones intercepte toutes les demandes de budget des 3 boucles
        if isinstance(msg, dict) and msg.get("type") == "demande_budget":
            argent = self.sdk.get_player_status()["money"]
            demandeur = msg.get("demandeur") # "ship", "trader" ou "upgrader"
            motif = msg.get("motif")         # "fuel", "repair", "trade", "upgrade"...

            # Règles de priorité pour éviter la faillite :
            # - Carburant/Réparation (vital pour faire tourner les vaisseaux) : réserve min 100
            # - Achat de marchandises (Trader) : réserve min 300
            # - Achats lourds (Upgrader : vaisseaux/modules) : réserve min 1000
            if motif in ["fuel", "repair"]:
                decision = "oui" if argent > 100 else "non"
            elif demandeur == "trader":
                decision = "oui" if argent > 300 else "non"
            else:
                decision = "oui" if argent > 1000 else "non"

            self.log(f"Demande de {demandeur} ({motif}) -> {decision.upper()} (Solde: {argent})")

            # Envoi de la réponse ciblée
            self.msg.put(
                type="reponse_budget",
                cible=demandeur,
                ship_id=msg.get("ship_id"),
                motif=motif,
                reponse=decision  # "oui" ou "non"
            )

    def loop(self):
        # Davy Jones n'a pas d'action périodique, il réagit instantanément aux messages
        return 5
