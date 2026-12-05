from mbeta.rapport import Bilan, duree_lisible
from mbeta.supabase import Supabase, entetes, est_jwt

JWT = "eyJhbGciOiJIUzI1NiJ9.eyJyb2xlIjoic2VydmljZV9yb2xlIn0.signature"
NOUVELLE = "sb_secret_abcdefghijklmnop"


def test_ancienne_cle_service_role():
    assert est_jwt(JWT)
    assert entetes(JWT) == {"apikey": JWT, "Authorization": f"Bearer {JWT}"}


def test_nouvelle_cle_secrete():
    assert not est_jwt(NOUVELLE)
    assert entetes(NOUVELLE) == {"apikey": NOUVELLE}


def test_la_cle_nest_jamais_affichee():
    sb = Supabase("https://exemple.supabase.co/", NOUVELLE)
    assert NOUVELLE not in repr(sb)
    assert sb.url == "https://exemple.supabase.co"


def test_compte_rendu_en_francais():
    b = Bilan(a_faire=10, generes=7, erreurs=["phrase x : erreur"], calcul_s=300, son_s=60, total_s=600, chargement_s=45)
    texte = b.texte()
    assert "Sons générés : **7**" in texte
    assert "En erreur : **1**" in texte
    assert "Restants (pour la prochaine exécution) : **2**" in texte
    assert "5.0 secondes de calcul par seconde de son" in texte
    assert "Minutes GitHub consommées (estimation) : **environ 11 min**" in texte
    assert duree_lisible(3725) == "1 h 02 min"
