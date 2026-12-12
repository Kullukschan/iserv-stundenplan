#!/usr/bin/env python3
"""
Stundenplan-Solver für den Stundenplaner (stundenplan.html).

Baut aus den Plandaten ein ganzzahliges Optimierungsmodell und löst es mit
Google OR-Tools CP-SAT (Constraint Programming / SAT, mathematische Optimierung
mit Nebenbedingungen).

Muss-Bedingungen (harte Nebenbedingungen):
  - keine Lehrkraft, keine Klasse und kein Wunschraum doppelt belegt
    (über echte Uhrzeiten, auch zwischen Abteilungen mit verschiedenen Zeitrastern)
  - Schienen: alle Kurse einer Schiene gleichzeitig
  - Muss-Sperrzeiten, sonstige Veranstaltungen und fixierte Stunden
  - Muss-Regeln aus dem Reiter „Regeln“
  - gleichzeitig höchstens so viele Kurse wie Räume vorhanden sind
Soll-Bedingungen gehen mit ihrem Gewicht in die Zielfunktion ein.
Stunden, die sich nicht stecken lassen, bleiben offen (sehr hohe Strafe) – so
gibt es immer eine Lösung und einen Bericht.

Aufruf:
  python stundenplan_solver.py --server            # lokaler Dienst für das Webtool (Port 8765)
  python stundenplan_solver.py auftrag.json [ergebnis.json]   # Datei-Modus
"""
import json
import os
import sys
import time
from collections import defaultdict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from ortools.sat.python import cp_model

VERSION = "1.0"
PORT = 8765
UNPLACED = 100_000   # Strafe für eine nicht gesteckte Stunde
SOFT_BLOCK = 5       # Gewicht einer Soll-Sperrzeit
DAYS = ["Mo", "Di", "Mi", "Do", "Fr"]
DAY_NAMES = ["Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag"]


def tmin(s):
    try:
        h, m = str(s).split(":")[:2]
        return int(h) * 60 + int(m)
    except Exception:
        return None


def grade_of(name):
    digits = ""
    for ch in str(name or ""):
        if ch.isdigit():
            digits += ch
        else:
            break
    return int(digits) if digits else None


def solve(payload):
    t0 = time.time()
    d = payload["data"]
    opts = payload.get("options", {})
    rebuild = opts.get("mode") == "rebuild"
    seconds = float(opts.get("seconds", 60))

    courses = {c["id"]: c for c in d.get("courses", [])}
    classes = {c["id"]: c for c in d.get("classes", [])}
    teachers = {t["id"]: t for t in d.get("teachers", [])}
    rooms = {r["id"]: r for r in d.get("rooms", [])}
    depts = {x["id"]: x for x in d.get("departments", [])}
    bands = {b["id"]: b for b in d.get("bands", [])}
    lessons = d.get("lessons", [])
    first_dept = d["departments"][0]["id"] if d.get("departments") else None

    def course_dept(c):
        for cid in c.get("classIds", []):
            if cid in classes and classes[cid].get("departmentId") in depts:
                return classes[cid]["departmentId"]
        return first_dept

    def label(c):
        return c.get("title") or f'{c["subject"]} {"/".join(classes.get(i, {}).get("name", "?") for i in c.get("classIds", []))}'

    # ---------- Positionen (Zeitraster-Felder) ----------
    positions = []          # dicts: id, dept, day, slot, f, t, idx, period
    pos_by_dept = defaultdict(list)
    slot_index = {}
    for dep in depts.values():
        for di, slots in enumerate(dep.get("days", [])[:5]):
            idx = 0
            for s in slots:
                if s.get("type") != "lesson":
                    continue
                f, t = tmin(s.get("from")), tmin(s.get("to"))
                if f is None or t is None or t <= f:
                    continue
                p = {"id": len(positions), "dept": dep["id"], "day": di, "slot": s["id"], "f": f, "t": t, "idx": idx,
                     "period": grade_of(s.get("label"))}
                positions.append(p)
                pos_by_dept[dep["id"]].append(p)
                slot_index[(dep["id"], di, s["id"])] = p
                idx += 1

    def slot_of(l):
        return slot_index.get((l.get("deptId"), l.get("day"), l.get("slotId")))

    # ---------- feste Belegungen ----------
    pinned_groups = {l["bandLessonId"] for l in lessons if l.get("pinned") and l.get("bandLessonId")}

    def is_fixed(l):
        if not rebuild:
            return True
        return bool(l.get("pinned")) or (l.get("bandLessonId") in pinned_groups)

    fixed = [l for l in lessons if is_fixed(l) and slot_of(l) and l.get("courseId") in courses]
    removed = [l["id"] for l in lessons if not is_fixed(l)]

    # Belegung je Ressource: (art, id) -> [(day, f, t)]
    busy = defaultdict(list)
    fixed_course_pos = defaultdict(list)   # courseId -> [position]
    seen_group_class = set()
    for l in fixed:
        p = slot_of(l)
        c = courses[l["courseId"]]
        fixed_course_pos[c["id"]].append(p)
        if c.get("teacherId"):
            busy[("t", c["teacherId"])].append((p["day"], p["f"], p["t"]))
        for cid in c.get("classIds", []):
            key = (l.get("bandLessonId"), cid)
            if l.get("bandLessonId") and key in seen_group_class:
                continue
            seen_group_class.add(key)
            busy[("c", cid)].append((p["day"], p["f"], p["t"]))
        if l.get("roomId"):
            busy[("r", l["roomId"])].append((p["day"], p["f"], p["t"]))
    for ev in d.get("events", []):
        f, t = tmin(ev.get("from")), tmin(ev.get("to"))
        if f is None or t is None:
            continue
        for tid in ev.get("teacherIds", []):
            busy[("t", tid)].append((ev["day"], f, t))
        for cid in ev.get("classIds", []):
            busy[("c", cid)].append((ev["day"], f, t))
        if ev.get("roomId"):
            busy[("r", ev["roomId"])].append((ev["day"], f, t))

    def blocks(kind, rid):
        obj = {"t": teachers, "c": classes, "r": rooms}[kind].get(rid) or {}
        out = []
        for b in obj.get("blocks", []) or []:
            f, t = tmin(b.get("from")), tmin(b.get("to"))
            if f is not None and t is not None:
                out.append((b.get("day"), f, t, b.get("hard", True) is not False))
        return out

    def overlaps(p, day, f, t):
        return p["day"] == day and p["f"] < t and f < p["t"]

    # ---------- Einheiten (was gesteckt werden muss) ----------
    units = []

    def add_unit(kind, course_ids, band_id=None):
        cs = [courses[i] for i in course_ids if i in courses]
        if not cs:
            return
        res = defaultdict(int)
        for c in cs:
            if c.get("teacherId"):
                res[("t", c["teacherId"])] += 1
            if c.get("roomId"):
                res[("r", c["roomId"])] += 1
        for cid in {cid for c in cs for cid in c.get("classIds", [])}:
            res[("c", cid)] += 1
        units.append({"id": len(units), "kind": kind, "courses": cs, "band": band_id, "dept": course_dept(cs[0]),
                      "res": dict(res), "needRooms": sum(1 for c in cs if not c.get("roomId")),
                      "name": f'Schiene {bands[band_id]["name"]}' if band_id else label(cs[0])})

    band_hours = defaultdict(int)
    for b in bands.values():
        members = [m for m in b.get("members", []) if m in courses]
        for m in members:
            band_hours[m] += int(b.get("hours") or 0)
        fixed_groups = {l["bandLessonId"] for l in fixed if l.get("bandId") == b["id"]}
        for _ in range(max(0, int(b.get("hours") or 0) - len(fixed_groups))):
            add_unit("band", members, b["id"])
    for c in courses.values():
        fixed_single = sum(1 for l in fixed if l["courseId"] == c["id"] and not l.get("bandId"))
        for _ in range(max(0, int(c.get("hours") or 0) - band_hours[c["id"]] - fixed_single)):
            add_unit("course", [c["id"]])

    # ---------- Regeln: Geltungsbereich ----------
    rules = d.get("rules", []) or []

    def scope_course(rule, c, band_id=None):
        for sc in rule.get("scope", []) or []:
            v, k = sc.get("value"), sc.get("kind")
            if not v:
                continue
            if k == "subject" and c["subject"] != v: return False
            if k == "course" and c["id"] != v: return False
            if k == "band" and band_id != v: return False
            if k == "class" and v not in c.get("classIds", []): return False
            if k == "grade" and not any(grade_of(classes.get(i, {}).get("name")) == int(v) for i in c.get("classIds", [])): return False
            if k == "dept" and course_dept(c) != v: return False
            if k == "teacher" and c.get("teacherId") != v: return False
            if k == "room" and c.get("roomId") != v: return False
        return True

    def scope_class(rule, cl):
        for sc in rule.get("scope", []) or []:
            v, k = sc.get("value"), sc.get("kind")
            if not v:
                continue
            if k == "class" and cl["id"] != v: return False
            if k == "grade" and grade_of(cl.get("name")) != int(v): return False
            if k == "dept" and cl.get("departmentId") != v: return False
        return True

    def scope_teacher(rule, t):
        return all(not sc.get("value") or sc.get("kind") != "teacher" or t["id"] == sc["value"] for sc in rule.get("scope", []) or [])

    def in_window(rule, p):
        pr = rule["params"]
        days = pr.get("days") or []
        if days and p["day"] not in days:
            return False
        if pr.get("unit", "stunde") == "stunde":
            if p["period"] is None:
                return False
            return float(pr.get("from", 0)) <= p["period"] <= float(pr.get("to", 99))
        f, t = tmin(pr.get("from")), tmin(pr.get("to"))
        return f is not None and t is not None and p["f"] < t and f < p["t"]

    # ---------- Modell ----------
    m = cp_model.CpModel()
    x = {}                 # (unit, pos) -> BoolVar
    placed = {}            # unit -> BoolVar
    penalties = []         # (weight, var)
    report_unplaceable = {}

    for u in units:
        allowed = []
        reason = None
        for p in pos_by_dept.get(u["dept"], []):
            bad = None
            for (kind, rid), mult in u["res"].items():
                if mult > 1:
                    bad = f"{teachers.get(rid, {}).get('short', '?')} unterrichtet mehrere Kurse dieser Schiene" if kind == "t" else "Wunschraum mehrfach in der Schiene"
                    break
                if any(overlaps(p, *b) for b in busy[(kind, rid)]):
                    bad = "belegt"
                    continue
                if any(hard and overlaps(p, day, f, t) for day, f, t, hard in blocks(kind, rid)):
                    bad = "Sperrzeit"
            if bad and "Schiene" in bad:
                reason = bad
                allowed = []
                break
            # Muss-Zeitfenster
            if not bad:
                for r in rules:
                    if r.get("type") == "window" and r.get("hard") and any(scope_course(r, c, u["band"]) for c in u["courses"]):
                        inside = in_window(r, p)
                        if (r["params"].get("mode") == "nie") == inside:
                            bad = "Regel"
                            break
            if not bad:
                allowed.append(p)
        if not allowed:
            report_unplaceable[u["id"]] = reason or "kein zulässiges Feld (Sperrzeiten, feste Belegungen oder Muss-Regeln)"
        placed[u["id"]] = m.NewBoolVar(f"placed_{u['id']}")
        for p in allowed:
            x[(u["id"], p["id"])] = m.NewBoolVar(f"x_{u['id']}_{p['id']}")
            # Soll-Sperrzeiten
            for (kind, rid) in u["res"]:
                for day, f, t, hard in blocks(kind, rid):
                    if not hard and overlaps(p, day, f, t):
                        penalties.append((SOFT_BLOCK, x[(u["id"], p["id"])]))
        m.Add(sum(x[(u["id"], p["id"])] for p in allowed) == placed[u["id"]])
        penalties.append((UNPLACED, placed[u["id"]].Not()))

    unit_pos = defaultdict(list)   # unit -> [(pos, var)]
    for (ui, pi), var in x.items():
        unit_pos[ui].append((positions[pi], var))

    # Keine Doppelbelegung: an jedem Startzeitpunkt höchstens eine Belegung je Ressource
    starts = defaultdict(set)
    for p in positions:
        starts[p["day"]].add(p["f"])
    cover = defaultdict(list)
    room_need = defaultdict(list)
    for u in units:
        for p, var in unit_pos[u["id"]]:
            for s in starts[p["day"]]:
                if p["f"] <= s < p["t"]:
                    for key in u["res"]:
                        cover[(key, p["day"], s)].append(var)
                    if u["needRooms"]:
                        room_need[(p["day"], s)].append((u["needRooms"], var))
    for vars_ in cover.values():
        if len(vars_) > 1:
            m.Add(sum(vars_) <= 1)
    # Raumanzahl: gleichzeitig nicht mehr Kurse als Räume
    for (day, s), items in room_need.items():
        used_fixed = len({rid for (kind, rid), occ in busy.items() if kind == "r" for (dd, f, t) in occ if dd == day and f <= s < t})
        wish_rooms = {c["roomId"] for u in units for c in u["courses"] if c.get("roomId")}
        free = len(rooms) - used_fixed - len(wish_rooms - {rid for (kind, rid) in busy if kind == "r"})
        m.Add(sum(n * v for n, v in items) <= max(0, free))

    # Symmetrie: gleiche Einheiten in fester Reihenfolge
    groups = defaultdict(list)
    for u in units:
        groups[(u["kind"], u["band"] or u["courses"][0]["id"])].append(u["id"])
    for ids in groups.values():
        for a, b in zip(ids, ids[1:]):
            m.Add(placed[a] >= placed[b])
            m.Add(sum(p["id"] * v for p, v in unit_pos[a]) <= sum(p["id"] * v for p, v in unit_pos[b])).OnlyEnforceIf(placed[b])

    # Hilfsgrößen: Kurs an Position (Variablen + feste Anzahl)
    course_at = defaultdict(list)        # (courseId, posId) -> [var]
    course_band_at = defaultdict(list)   # (courseId, bandId, posId) -> [var]
    for u in units:
        for p, var in unit_pos[u["id"]]:
            for c in u["courses"]:
                course_at[(c["id"], p["id"])].append(var)
                course_band_at[(c["id"], u["band"], p["id"])].append(var)
    fixed_at = defaultdict(int)
    for cid, ps in fixed_course_pos.items():
        for p in ps:
            fixed_at[(cid, p["id"])] += 1

    def X(cid, p):
        return sum(course_at[(cid, p["id"])]) + fixed_at[(cid, p["id"])]

    def by_day(dep):
        out = defaultdict(list)
        for p in pos_by_dept.get(dep, []):
            out[p["day"]].append(p)
        for v in out.values():
            v.sort(key=lambda q: q["idx"])
        return out

    def restrict(hard, weight, expr_le, bound, name):
        """expr <= bound als Muss- oder Soll-Bedingung."""
        if hard:
            m.Add(expr_le <= bound)
        else:
            e = m.NewIntVar(0, 50, name)
            m.Add(e >= expr_le - bound)
            penalties.append((weight, e))

    def day_flag(expr, name):
        y = m.NewBoolVar(name)
        m.Add(expr >= 1).OnlyEnforceIf(y)
        m.Add(expr == 0).OnlyEnforceIf(y.Not())
        return y

    unsupported = []
    for ri, r in enumerate(rules):
        typ, pr, hard = r.get("type"), r.get("params", {}), bool(r.get("hard"))
        w = int(r.get("weight") or 5)
        tag = f"r{ri}"
        if typ == "window":
            if hard:
                continue  # oben als verbotene Felder behandelt
            for u in units:
                if any(scope_course(r, c, u["band"]) for c in u["courses"]):
                    for p, var in unit_pos[u["id"]]:
                        if (pr.get("mode") == "nie") == in_window(r, p):
                            penalties.append((w, var))
        elif typ in ("perDay", "double", "spread"):
            for c in courses.values():
                if not scope_course(r, c, None) and not any(scope_course(r, c, b) for b in bands if c["id"] in bands[b].get("members", [])):
                    continue
                days = by_day(course_dept(c))
                flags, singles = [], []
                for di in range(5):
                    ps = days.get(di, [])
                    cnt = sum(X(c["id"], p) for p in ps)
                    if typ == "perDay":
                        n = int(pr.get("n", 1))
                        if pr.get("op") in ("max", "eq"):
                            restrict(hard, w, cnt, n, f"{tag}_{c['id']}_{di}_max")
                        if pr.get("op") in ("min", "eq"):
                            y = day_flag(cnt, f"{tag}_{c['id']}_{di}_y")
                            restrict(hard, w, n * y - cnt, 0, f"{tag}_{c['id']}_{di}_min")
                    elif typ == "double":
                        if pr.get("mode") == "immer":
                            # Doppelstunden-Paare (benachbarte Felder, nicht überlappend); übrig bleibende Einzelstunden zählen
                            pv = []
                            for i in range(len(ps) - 1):
                                v = m.NewBoolVar(f"{tag}_{c['id']}_{ps[i]['id']}_pair")
                                m.Add(v <= X(c["id"], ps[i]))
                                m.Add(v <= X(c["id"], ps[i + 1]))
                                if pv:
                                    m.Add(pv[-1] + v <= 1)
                                pv.append(v)
                            singles.append(cnt - 2 * sum(pv))
                        else:
                            for i in range(len(ps) - 1):
                                restrict(hard, w, X(c["id"], ps[i]) + X(c["id"], ps[i + 1]), 1, f"{tag}_{c['id']}_{ps[i]['id']}_nodbl")
                    elif typ == "spread":
                        flags.append(day_flag(cnt, f"{tag}_{c['id']}_{di}_f"))
                if singles:
                    # Bei ungerader Stundenzahl ist genau eine Einzelstunde erlaubt
                    restrict(hard, w, sum(singles), int(c.get("hours") or 0) % 2, f"{tag}_{c['id']}_singles")
                if typ == "spread" and flags:
                    if pr.get("mode") == "minDays":
                        k = min(int(pr.get("n", 1)), int(c.get("hours") or 0))
                        restrict(hard, w, k - sum(flags), 0, f"{tag}_{c['id']}_spread")
                    else:
                        for a, b in zip(flags, flags[1:]):
                            restrict(hard, w, a + b, 1, f"{tag}_{c['id']}_consec")
        elif typ in ("order", "classLoad"):
            for cl in classes.values():
                days = by_day(cl.get("departmentId"))
                if typ == "classLoad" and not scope_class(r, cl):
                    continue
                cl_courses = [c for c in courses.values() if cl["id"] in c.get("classIds", [])]
                for di in range(5):
                    ps = days.get(di, [])
                    if typ == "order":
                        a_c = [c for c in cl_courses if scope_course(r, c, None)]
                        b_c = [c for c in cl_courses if c["subject"] == pr.get("subject")]
                        if not a_c or not b_c:
                            continue
                        for p, q in zip(ps, ps[1:]):
                            first, second = (p, q) if pr.get("rel") == "before" else (q, p)
                            A = sum(X(c["id"], first) for c in a_c)
                            B = sum(X(c["id"], second) for c in b_c)
                            restrict(hard, w, A + B, 1, f"{tag}_{cl['id']}_{p['id']}")
                    else:
                        # Belegung der Klasse je Feld (Schienen zählen einmal)
                        occ = []
                        for p in ps:
                            vars_ = [v for u in units if ("c", cl["id"]) in u["res"] for q, v in unit_pos[u["id"]] if q["id"] == p["id"]]
                            fixed_n = 1 if any(overlaps(p, *b) for b in busy[("c", cl["id"])]) else 0
                            occ.append(sum(vars_) + fixed_n)
                        restrict(hard, w, sum(occ), int(pr.get("max", 99)), f"{tag}_{cl['id']}_{di}_max")
                        if pr.get("noGaps"):
                            for i in range(len(occ)):
                                for j in range(i + 1, len(occ)):
                                    for k in range(j + 1, len(occ)):
                                        restrict(hard, w, occ[i] + occ[k] - occ[j], 1, f"{tag}_{cl['id']}_{di}_{i}{j}{k}")
        elif typ == "teacherLoad":
            for t in teachers.values():
                if not scope_teacher(r, t):
                    continue
                tunits = [u for u in units if ("t", t["id"]) in u["res"]]
                if not tunits and not busy[("t", t["id"])]:
                    continue
                flags, gaps = [], []
                # Hauptabteilung der Lehrkraft für Freistunden
                main = max(depts, key=lambda dep: sum(1 for u in tunits if u["dept"] == dep)) if tunits else first_dept
                mdays = by_day(main)
                for di in range(5):
                    cnt = sum(v for u in tunits for p, v in unit_pos[u["id"]] if p["day"] == di) + sum(1 for b in busy[("t", t["id"])] if b[0] == di)
                    restrict(hard, w, cnt, int(pr.get("max", 99)), f"{tag}_{t['id']}_{di}_max")
                    flags.append(day_flag(cnt, f"{tag}_{t['id']}_{di}_f"))
                    occ = []
                    for p in mdays.get(di, []):
                        vars_ = [v for u in tunits for q, v in unit_pos[u["id"]] if overlaps(q, p["day"], p["f"], p["t"])]
                        fixed_n = 1 if any(overlaps(p, *b) for b in busy[("t", t["id"])]) else 0
                        o = m.NewBoolVar(f"{tag}_{t['id']}_{p['id']}_o")
                        m.Add(sum(vars_) + fixed_n >= 1).OnlyEnforceIf(o)
                        m.Add(sum(vars_) + fixed_n == 0).OnlyEnforceIf(o.Not())
                        occ.append(o)
                    for j in range(1, len(occ) - 1):
                        g = m.NewBoolVar(f"{tag}_{t['id']}_{di}_{j}_gap")
                        for i in range(j):
                            for k in range(j + 1, len(occ)):
                                m.Add(g >= occ[i] + occ[k] - occ[j] - 1)
                        gaps.append(g)
                if gaps:
                    restrict(hard, w, sum(gaps), int(pr.get("maxGaps", 99)), f"{tag}_{t['id']}_gaps")
                if pr.get("freeDay"):
                    restrict(hard, w, sum(flags), 4, f"{tag}_{t['id']}_free")
        elif typ == "notTogether":
            other = [u for u in units if any(c["subject"] == pr.get("subject") for c in u["courses"])]
            for u in units:
                if not any(scope_course(r, c, u["band"]) for c in u["courses"]):
                    continue
                for v in other:
                    if v is u:
                        continue
                    for p, a in unit_pos[u["id"]]:
                        for q, b in unit_pos[v["id"]]:
                            if overlaps(p, q["day"], q["f"], q["t"]):
                                restrict(hard, w, a + b, 1, f"{tag}_{u['id']}_{v['id']}")
        else:
            unsupported.append(r.get("type"))

    # Startlösung: bisherige Lage (bei „alles neu“)
    if rebuild:
        old = defaultdict(list)
        for l in lessons:
            if l["id"] in removed and slot_of(l):
                key = ("band", l.get("bandId")) if l.get("bandId") else ("course", l["courseId"])
                old[key].append(slot_of(l)["id"])
        for (kind, ref), ids in groups.items():
            hint = sorted(set(old.get((kind, ref), [])))
            for ui, pid in zip(ids, hint):
                if (ui, pid) in x:
                    m.AddHint(x[(ui, pid)], 1)

    m.Minimize(sum(wt * v for wt, v in penalties))
    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = seconds
    solver.parameters.num_workers = 8
    status = solver.Solve(m)
    status_name = solver.StatusName(status)

    result = {"version": VERSION, "status": status_name, "seconds": round(time.time() - t0, 1),
              "removedLessonIds": removed, "placements": [], "unplaced": [], "objective": None,
              "units": len(units), "unsupportedRules": sorted(set(unsupported))}
    if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        result["message"] = "Keine Lösung gefunden. Bitte Muss-Regeln prüfen oder mehr Zeit geben."
        return result
    result["objective"] = solver.ObjectiveValue()
    result["optimal"] = status == cp_model.OPTIMAL
    result["bound"] = solver.BestObjectiveBound()
    for u in units:
        pos = next((p for p, v in unit_pos[u["id"]] if solver.Value(v)), None)
        if pos is None:
            result["unplaced"].append(f'{u["name"]}: {report_unplaceable.get(u["id"], "kein freier Platz ohne Muss-Verstoß")}')
            continue
        result["placements"].append({"courseIds": [c["id"] for c in u["courses"]], "bandId": u["band"],
                                     "day": pos["day"], "deptId": pos["dept"], "slotId": pos["slot"]})
    soft = sum(wt * solver.Value(v) for wt, v in penalties if wt != UNPLACED)
    result["softPenalty"] = soft
    return result


class Handler(BaseHTTPRequestHandler):
    def _cors(self):
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.send_header("Access-Control-Allow-Private-Network", "true")

    def do_OPTIONS(self):
        self.send_response(204)
        self._cors()
        self.end_headers()

    def _json(self, code, obj):
        body = json.dumps(obj).encode("utf-8")
        self.send_response(code)
        self._cors()
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path.startswith("/status"):
            return self._json(200, {"ok": True, "version": VERSION, "solver": "OR-Tools CP-SAT"})
        self._json(404, {"error": "unbekannt"})

    def do_POST(self):
        if not self.path.startswith("/solve"):
            return self._json(404, {"error": "unbekannt"})
        try:
            n = int(self.headers.get("Content-Length", 0))
            payload = json.loads(self.rfile.read(n).decode("utf-8"))
            print(f"Planungsauftrag erhalten, rechne bis zu {payload.get('options', {}).get('seconds', 60)} s …", flush=True)
            res = solve(payload)
            print(f"Fertig: {res['status']}, {len(res['placements'])} gesteckt, {len(res['unplaced'])} offen, {res['seconds']} s", flush=True)
            self._json(200, res)
        except Exception as e:  # Fehler an das Webtool melden
            self._json(500, {"error": str(e)})

    def log_message(self, *args):
        pass


def main():
    if len(sys.argv) >= 2 and sys.argv[1] == "--server":
        print(f"Stundenplan-Solver {VERSION} läuft auf http://127.0.0.1:{PORT}  (Beenden mit Strg+C)", flush=True)
        ThreadingHTTPServer(("127.0.0.1", PORT), Handler).serve_forever()
    elif len(sys.argv) >= 2:
        with open(sys.argv[1], encoding="utf-8") as fh:
            payload = json.load(fh)
        if "data" not in payload:   # reine Datendatei aus „Speichern“
            payload = {"data": payload, "options": {"mode": "open", "seconds": 60}}
        res = solve(payload)
        out = sys.argv[2] if len(sys.argv) >= 3 else os.path.join(os.path.dirname(os.path.abspath(sys.argv[1])), "ergebnis.json")
        with open(out, "w", encoding="utf-8") as fh:
            json.dump(res, fh, ensure_ascii=False, indent=1)
        print(f"{res['status']}: {len(res['placements'])} gesteckt, {len(res['unplaced'])} offen -> {out}")
    else:
        print(__doc__)


if __name__ == "__main__":
    main()
