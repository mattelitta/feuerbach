"""Dati di una gara in tabelle, per l'esportazione in Excel e CSV (foglio.py), dalla pagina Admin.

Gli stessi conti di display e PDF (engine.compute_state, rank_teams): classifica attuale (a gara terminata con la
classifica finale calcolata è quella), con le posizioni solo per le squadre in gara e le ospiti in fondo.
I tempi sono sia "mm:ss" sia in secondi (per i calcoli); gli orari nell'ora locale del computer.
"""
from datetime import datetime

from gdm import formato
from gdm.engine import compute_state, rank_teams
from gdm.foglio import Tabella
from gdm.models import Competition

TABELLE = {  # chiave nell'indirizzo -> nome del foglio
    "gara": "Gara",
    "classifica": "Classifica",
    "stato": "Stato gara",
    "problemi": "Problemi",
    "consegne": "Consegne",
    "jolly": "Jolly",
    "bonus": "Bonus e penalità",
}


def _ora(utc: datetime | None) -> str:
    return (utc + (datetime.now() - datetime.utcnow())).strftime("%d/%m/%Y %H:%M:%S") if utc else ""


def tabelle(comp: Competition, solo: str | None = None) -> list[Tabella]:
    """Le tabelle della gara (tutte, o solo quella con la chiave `solo`). Richiede le relazioni caricate."""
    prob_states, team_scores = compute_state(comp)
    squadre = {t.id: t for t in comp.teams}
    problemi = {p.id: p for p in comp.problems}
    problemi_ord = sorted(comp.problems, key=lambda p: p.number)
    ordinate = rank_teams(team_scores, comp)
    out: list[Tabella] = []

    def vuole(chiave):
        return solo is None or solo == chiave

    if vuole("gara"):
        righe = [
            ["Nome", comp.name], ["Data", comp.date or ""], ["Stato", formato.etichetta_stato(comp.status)],
            ["Tempo di gara", formato.mmss(comp.elapsed_seconds())], ["Durata (min)", comp.duration_minutes],
            ["Squadre", len(comp.teams)], ["Problemi", len(comp.problems)],
            ["Valore iniziale", comp.initial_value], ["n", comp.n], ["k", comp.k],
            ["Punteggio iniziale squadre", comp.effective_starting_score],
            ["Tempo jolly (min)", comp.jolly_time_minutes], ["Minuto soglia", comp.threshold_minute],
            ["Minuto oscuramento", comp.blackout_minute],
            ["Squadre qualificate", comp.num_qualified or ""],
            ["Bonus prima consegna", ", ".join(map(str, comp.first_delivery_bonuses))],
            ["Bonus full", ", ".join(map(str, comp.full_bonuses))],
            ["Classifica finale calcolata", _ora(comp.final_computed_at) or "no"],
            ["Esportato il", datetime.now().strftime("%d/%m/%Y %H:%M:%S")],
        ]
        out.append((TABELLE["gara"], ["Voce", "Valore"], righe))

    if vuole("classifica"):
        intest = ["Posizione", "Numero", "Squadra", "Città", "Ospite", "Punti"] + (["Qualificata"] if comp.num_qualified else [])
        righe, pos = [], 0
        for ts in ordinate:
            if not ts.is_guest:
                pos += 1
            riga = [None if ts.is_guest else pos, ts.number, ts.name, ts.city, ts.is_guest, ts.total]
            if comp.num_qualified:
                riga.append(not ts.is_guest and pos <= comp.num_qualified)
            righe.append(riga)
        out.append((TABELLE["classifica"], intest, righe))

    if vuole("stato"):
        intest = ["Numero", "Squadra"] + [f"P{p.number:02d}" for p in problemi_ord] + \
                 ["Jolly", "Bonus completamento", "Bonus e penalità", "Totale"]
        righe = []
        for ts in ordinate:
            celle = []
            for p in problemi_ord:
                tentato = ts.problem_solved.get(p.id) or ts.problem_errors.get(p.id)
                celle.append(ts.problem_contributions.get(p.id, 0) if tentato else None)
            jolly = problemi.get(ts.jolly_problem_id)
            righe.append([ts.number, ts.name] + celle + [jolly.number if jolly else None, ts.full_bonus_earned,
                                                        ts.penalty_total, ts.total])
        out.append((TABELLE["stato"], intest, righe))

    if vuole("problemi"):
        righe = []
        for ps in sorted(prob_states.values(), key=lambda p: p.number):
            p = problemi.get(ps.problem_id)
            righe.append([ps.number, ps.name, p.answer if p else "", ps.value, len(ps.solvers),
                          sum(ps.error_counts.values())])
        out.append((TABELLE["problemi"], ["Numero", "Problema", "Risposta", "Valore", "Risolto da (squadre)",
                                          "Risposte errate"], righe))

    if vuole("consegne"):
        righe = []
        ordinate_c = sorted(comp.submissions, key=lambda s: (s.game_seconds, s.submitted_at))
        for i, s in enumerate(ordinate_c, start=1):
            t, p = squadre.get(s.team_id), problemi.get(s.problem_id)
            righe.append([i, formato.mmss(s.game_seconds), round(s.game_seconds, 1),
                          t.number if t else None, t.name if t else "", p.number if p else None, p.name if p else "",
                          s.answer, "corretta" if s.is_correct else "errata", s.is_post_game,
                          bool(s.added_by_admin), _ora(s.submitted_at)])
        out.append((TABELLE["consegne"], ["N", "Tempo di gara", "Secondi", "Numero squadra", "Squadra",
                                          "Numero problema", "Problema", "Risposta", "Esito", "Dopo la fine",
                                          "Aggiunta da Admin", "Ora"], righe))

    if vuole("jolly"):
        righe = []
        for j in sorted(comp.jolly_choices, key=lambda j: squadre[j.team_id].number if j.team_id in squadre else 0):
            t, p = squadre.get(j.team_id), problemi.get(j.problem_id)
            righe.append([t.number if t else None, t.name if t else "", p.number if p else None, p.name if p else "",
                          formato.mmss(j.game_seconds), round(j.game_seconds, 1)])
        out.append((TABELLE["jolly"], ["Numero squadra", "Squadra", "Numero problema", "Problema", "Tempo di gara",
                                       "Secondi"], righe))

    if vuole("bonus"):
        righe = []
        for b in sorted(comp.penalties, key=lambda b: b.created_at or datetime.min):
            t = squadre.get(b.team_id)
            righe.append([t.number if t else None, t.name if t else "", b.value, b.note or "", _ora(b.created_at)])
        out.append((TABELLE["bonus"], ["Numero squadra", "Squadra", "Punti", "Nota", "Ora"], righe))

    return out
