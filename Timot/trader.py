from game import GameActor
from trader import Trader
import json
import random
import time

class Trader(GameActor):
    def __init__(self, sdk, player_id, station_id, msg):
        GameActor.__init__(self, msg)
        self.player_id = player_id
        self.station_id = station_id
        self.sdk = sdk
        self.alive = True

    # Ici, j'initialise mon trader
   
        # avoir les prix du marché
    def get_market_price(self):
        return self.get("/market/prices")

        # acheter les ressources
    def buy_resource(self, sta, res, amnt):
        return self.post(f"/market/{sta}/buy/{res}/{amnt}")

        # vendre les ressources
    def sell_resource(self, sta, res, amnt):
        return self.post(f"/market/{sta}/sell/{res}/{amnt}")

        #info sur les ressources
    def get_resources_info(self):
        return self.get("/resources")

        # calcul approximatif d'un achat de ressources et autres achat potentiels
    def calculate_profit(self, sta, res, amnt): 
          profit = res - sta - amnt
          return profit 
    
        # Exécuté une seule fois
    def init(self):
        self.log("Init trader")      # Message à afficher dans les logs

    # Ici, je gère les messages envoyés par mes compatriotes
    def handle_message(self, src, msg):
        super().handle_message(src, msg)    # LAISSEZ ÇA ICI SVP

    # Ici, le code qui sera appelé en boucle
    # calcul restes 25%
    stock_actuel = 75
    capacite_max = 100
    stock_a_garder = capacite_max * 0.25  # 25 % de la capacité max

    if stock_actuel > stock_a_garder:
     surplus = stock_actuel - stock_a_garder  # 100 unités à vendre
     pourcentage_surplus = (surplus / capacite_max) * 100  # 10.0 % au-dessus du stock_a_garder
    
    print(f"Surplus à vendre : {surplus} unités (+{pourcentage_surplus:.1f} %)")


    while stock_actuel > 0:
    
    #envoie un message à la personne qui s'occupe du ship pour lui dire que le stockage est vide
    def loop(self):
        self.msg.put(trader_message="c'est bon, j'ai vendu les ressources")  
        return 1
    # Retourne le nombre de secondes à attendre avant l'exécution
    # de la prochaine boucle
    def loop(self):
        self.msg.put(trader_message="coucou") # Message à envoyer aux autres acteurs
        return 1    # J'ai décidé que j'attendrai 1 sec avant la prochaine boucle
