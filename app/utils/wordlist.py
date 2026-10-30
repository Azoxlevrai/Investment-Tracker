#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Liste de mots français courants (sans accents) pour générer des codes faciles à noter et à dicter,
par exemple « pomme-feutre-porte-nuage-sentier ».

La sécurité vient du nombre de mots : chaque mot tiré au hasard ajoute log2(len(WORDS)) bits.
"""

_RAW = """
abeille abricot absence acacia accord acier acteur adresse agenda agneau aiguille aile algue alibi allee
alpage amande ambre ameliore ami amour ananas ancre ange animal anneau antenne apero appel arbre arche
ardoise argent armoire arome arrivee artiste asperge assiette astre atelier atome aube auberge aurore auto
automne avenir avion avocat azur bac bague baie balai balcon baleine ballon bambou banane banc bande
banjo banque barbe barque barrage bassin bateau batterie beaute berger besace beurre bibliotheque bijou
bille billet biscuit blason bleuet bocal boite bonbon bonnet bord botte bouche boucle bouee bougie boule
bouquet bourse bouteau branche brasse bretelle brique brise brume bruyere buffet bureau buisson cabane
cable cacao cadeau cadran cafe cage cahier caillou caisse calme camion campagne canal canard canne canot
cantine cap capot caprice caravane carnet carotte carpe carreau carte cartable cascade casque casserole
castor cave cedre ceinture cerise cerf chaine chaise chalet chambre champ chant chapeau charbon chariot
chat chateau chaton chemin cheval cheveu chevre chiffre chocolat ciel cigale cigogne cinema cirque citron
citrouille clairon classe clavier clef climat cloche clocher clou clown cobalt cochon coffre colibri colline
colombe colonne comete compas concert conque copain coq corail corbeau corde cormoran corps cottage coton
couleur coupe cour couronne courrier coussin couteau couvert crabe crayon creme crepe crete crevette cristal
crocus cuisine cuivre cygne cyprès dahlia dalle dame danse date dauphin debut decor defi delice demain dent
desert dessin detour diamant dimanche disque docteur doigt dolmen domaine dos douche drap dragon drapeau
dune eau echarpe echelle eclair ecole ecran ecume ecureuil edredon eglise elan elephant email emeraude
empreinte encre endroit enfant engrenage enigme enveloppe epaule epee epice epine equipe escalier escargot
espace esprit essence etable etage etang etat ete etiquette etoile etude evier exemple exploit fable fabrique
facade faisan falaise famille fanfare farine fauteuil faucon fee fenetre fer ferme feu feuille feutre fiole
figue filet filon fleche fleur fleuve flocon flute foire foin foret forge fosse foudre foulard four fourmi
fraise framboise frein frere frise frite froment fruit fumee fusee gabarit gagnant galet galette gant garage
garcon gare gateau gazelle gazon geant gelee genet genou gerbe gibier gilet girafe givre glace glacon glaive
globe gomme gorge goutte grain graine grange gravier grelot grenier grenouille griffe grotte guepe guide
guitare gymnase hache haie hall hamac hameau hangar haricot harpe hasard hauteur helice herbe heron heure
hibou hirondelle hiver homard horloge hotel houle huile huitre hunier hutte iceberg idee ile image imprimeur
index indigo insecte iris ivoire jade jaguar jambe jardin jarre jasmin jaune jeton jeu jonc joie jongleur
jour journal jumelle jungle jupe jus kayak kiosque koala label lac lacet laine laiton lampe lance langue
lanterne lapin laurier lavande legume lentille leopard lettre levier lezard liane libellule lierre lievre
ligne lilas lime limite lin lion liquide liseron lit livre loge loisir loup louve lueur luge lumiere lune
lutin lycee machine magasin magie maillot main maison maitre mandarine manege manche manoir mante marais
marbre marche marge mariage marin marmotte marteau masque mat matin mechant medaille melon memoire menthe
mer merle mesure metal meteo meuble miel militaire millet minute miroir mission mitaine moineau moisson
moka molette monde monnaie montagne montre mont moteur motif moto mouche moulin mousse moutarde mouton
muguet mulet mur mure muscade musee musique myrtille nacre nage narcisse nappe navire neige nectar nenuphar
neveu nid nuage nuit numero noisette noix nord noyau ocean odeur oeuf offre oignon oiseau olive ombre onde
opale orage orange orchidee ordre oreille orge orme orteil os otarie ouragan ours outil ouvrier oxygene
page paille pain paire palais palmier panier panneau papier papillon paquet parc parfum parole partage
passage pate patin patrie pavage pavot payage pays peche pelle pelote peluche pendule pensee pente perche
perle perroquet persil pet petale phare photo piano pichet pierre pigeon pilote pin pinceau pingouin pion
piste pivoine place plage plaine plan planete plante plaque plateau plume pluie poche poele poeme poisson
poivre pole polo pomme pompier poney pont port portail porte portrait poste pot poule poulpe poussin
prairie presse prince printemps prisme prix profil promesse prune puits pull pupitre puzzle pyramide quai
quartz quille quinte rabot racine radar radeau radis rafale rail raisin rame ramier rampe rang rapide
raquette rayon recette recif reflet refuge regard reine relais renard renne repas reseau resine rhume
ricin rideau riviere riz robe robinet roc rocher roi roman ronce rond rose rosier rossignol roue rouge
rouleau route rubis ruche rue ruisseau sable sabot sac safran sagesse saison salade salon sapin sardine
satin sauce saule saumon savon scarabee scene schema scie seau secret seigle sel semaine sentier sequoia
serpent serre sieste signal silence sillon singe sirene sirop sitelle soie soir soldat soleil sommet
sonnette sorbet sorcier souris source sourire spirale stade statue steppe stylo sucre sud sultan sureau
tabac table tableau tablier tache taille talon tambour tamis tapis tarte tasse taupe taureau teinte temps
tente terrasse terre tete theatre the thym tigre timbre tisane toile toit tomate tonneau topaze tornade
torrent tortue totem toucan tour tourbe tournesol tracteur traineau train tramway trefle tresor tresse
tribu tricot trio troupeau truite tuile tulipe tunnel turquoise tuyau usine vache vague vallee vapeur
veilleuse velours velo vent verger verre verrou vert veste viaduc vigne village ville vin violette
violon vitrail voile voisin voiture volcan volet voyage wagon yaourt yeux zebre zenith zeste zinc zodiaque
"""

WORDS = sorted(set(w for w in _RAW.split() if 3 <= len(w) <= 12 and w.isalpha() and w.isascii()))
