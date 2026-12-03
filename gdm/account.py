"""Account di gara: display pubblico e squadre (vedi models.Account e auth.py).

- Ogni gara ha un display "Pubblico" e un account che apre solo quello (assicura_pubblico).
- Gli account delle squadre si creano a mano o uno per squadra (per_ogni_squadra).
- Nomi utente brevi e leggibili, con il numero della squadra ("liceo-galilei-07k3"); password leggibili ma imprevedibili
  ("Eulero-Tangente-4821": circa 15 milioni di combinazioni, con i tentativi di accesso limitati).
"""
import re
import secrets
import unicodedata

from gdm.models import Account, Competition, Display

MATEMATICI = [
    "Abel", "Agnesi", "Archimede", "Banach", "Bernoulli", "Bolyai", "Boole", "Brouwer", "Cantor", "Cardano",
    "Cartesio", "Cauchy", "Cavalieri", "Cayley", "Chebyshev", "Dedekind", "Diofanto", "Dirichlet", "Eratostene",
    "Erdos", "Euclide", "Eulero", "Fermat", "Fibonacci", "Fourier", "Galilei", "Galois", "Gauss", "Germain",
    "Hilbert", "Hipazia", "Jacobi", "Kepler", "Klein", "Kovalevskaja", "Lagrange", "Laplace", "Legendre",
    "Leibniz", "Levi-Civita", "Lobachevsky", "Mandelbrot", "Markov", "Mersenne", "Napier", "Newton", "Noether",
    "Pascal", "Peano", "Pitagora", "Poincare", "Ramanujan", "Riemann", "Ruffini", "Talete", "Tartaglia",
    "Turing", "Volterra", "Weierstrass", "Zenone",
]
OGGETTI = [
    "Asintoto", "Assioma", "Baricentro", "Binomio", "Bisettrice", "Cateto", "Cerchio", "Cilindro", "Cono",
    "Corollario", "Coseno", "Cubo", "Derivata", "Diagonale", "Dodecaedro", "Ellisse", "Esagono", "Fattoriale",
    "Frattale", "Frazione", "Funzione", "Grafo", "Icosaedro", "Integrale", "Iperbole", "Ipotenusa", "Lemma",
    "Limite", "Logaritmo", "Matrice", "Mediana", "Numeratore", "Ottaedro", "Parabola", "Parallelo", "Pentagono",
    "Perimetro", "Piramide", "Poligono", "Polinomio", "Prisma", "Quadrato", "Radice", "Raggio", "Rombo",
    "Secante", "Seno", "Sfera", "Simmetria", "Spirale", "Tangente", "Teorema", "Tetraedro", "Toro", "Trapezio",
    "Triangolo", "Vettore", "Vertice",
]
_SUFFISSO = "abcdefghjkmnpqrstuvwxyz23456789"  # niente l/1, o/0, i: si leggono e dettano senza confondersi


def nuova_password() -> str:
    return f"{secrets.choice(MATEMATICI)}-{secrets.choice(OGGETTI)}-{secrets.randbelow(9000) + 1000}"


def _base(testo: str) -> str:
    """Testo in minuscolo, senza accenti, con trattini: "Liceo Galilei (Pisa)" -> "liceo-galilei-pisa"."""
    t = unicodedata.normalize("NFKD", testo).encode("ascii", "ignore").decode().lower()
    t = re.sub(r"[^a-z0-9]+", "-", t).strip("-")
    if len(t) > 18:
        t = t[:18].rsplit("-", 1)[0] if "-" in t[:18] else t[:18]
    return t.strip("-") or "account"


def nome_valido(nome: str) -> str | None:
    """Nome utente scelto dall'Admin, normalizzato; None se non va bene."""
    nome = nome.strip().lower()
    return nome if re.fullmatch(r"[a-z0-9][a-z0-9._-]{1,39}", nome) else None


def nome_libero(db, base: str, numero: int | None = None) -> str:
    """Nome utente nuovo, diverso da quelli esistenti: la base, poi il numero della squadra (se c'è, così squadre
    dai nomi simili si distinguono) e caratteri casuali: "liceo-scientifico-07k3", "pubblico-4mz"."""
    base = _base(base)
    while True:
        casuali = "".join(secrets.choice(_SUFFISSO) for _ in range(2 if numero else 3))
        nome = f"{base}-{numero:02d}{casuali}" if numero else f"{base}-{casuali}"
        if not db.query(Account).filter(Account.username == nome).first():
            return nome


def assicura_pubblico(db, comp: Competition) -> bool:
    """Display "Pubblico" e account del display pubblico della gara, se mancano. True se ha creato qualcosa."""
    creato = False
    if comp.public_display() is None:
        comp.displays.append(Display(name="Pubblico", is_public=True, current_view="ranking"))
        creato = True
    if not any(a.kind == "pubblico" for a in comp.accounts):
        comp.accounts.append(Account(username=nome_libero(db, "pubblico"), kind="pubblico",
                                     password_plain=nuova_password()))
        creato = True
    if creato:
        db.commit()
    return creato


def squadre_coperte(comp: Competition) -> set[int]:
    """Squadre che hanno già almeno un account."""
    return {tid for a in comp.accounts if a.kind == "squadre" for tid in a.team_ids}


def per_ogni_squadra(db, comp: Competition) -> int:
    """Un account per ogni squadra che non ne ha ancora uno. Ritorna quanti ne ha creati."""
    coperte = squadre_coperte(comp)
    creati = 0
    for team in sorted(comp.teams, key=lambda t: t.number):
        if team.id in coperte:
            continue
        a = Account(username=nome_libero(db, team.name, team.number), kind="squadre", password_plain=nuova_password())
        a.team_ids = [team.id]
        comp.accounts.append(a)
        db.flush()  # il nome successivo deve vedere questo
        creati += 1
    db.commit()
    return creati
