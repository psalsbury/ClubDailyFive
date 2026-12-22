"""Broad question families: variants, seasons and different facts still conflict."""
import re


def banned_question(row):
    text = row['question_text'].lower()
    return bool(re.search(r"which (?:team|side).*?(?:scored first|first to score|opening goal|first goal)", text))


# Machine-made statistics that few supporters could know: used only once the better questions have had their turn.
DULL = re.compile(r'^v4bank\|efl\|(?:match_score|discipline|player_appearances|player_biography|season_record|runs)\|')


def is_dull(row):
    return bool(DULL.match(dict(row).get('semantic_key') or ''))


def match_keys(row):
    """A club/date key joins matches across datasets and hashed bank variants.

    Conservative: two fixtures for the same club/date also conflict. Season
    aggregates and transfer dates are not individual match references.
    """
    row = dict(row)
    text = row['question_text'].lower()
    if row.get('semantic_key', '').startswith(('seasonfact|', 'heritage|')):
        return set()
    if row.get('semantic_key', '').startswith('matchday|'):
        return {str(row['fact_date'])}
    topics = question_topics(row)
    if row.get('semantic_key','').startswith('v4bank|efl|') and not topics & {'match_score','discipline','cups','big_results'}:
        return set()
    linked = bool(topics & {'high_scoring', 'match_score', 'first_goal', 'attendance', 'cups'})
    linked |= 'hat-trick' in text or 'sent off' in text
    linked |= 'cards' in text and 'match' in text
    linked |= 'ended' in text and 'run' in text
    if not linked:
        return set()
    date = row.get('fact_date')
    if not date:
        raise ValueError('Match question missing fact_date: ' + row['question_text'])
    return {str(date)}


def is_trivia(row):
    """Club trivia slot: curated club facts and verified heritage (trophies, finals, managers, legends)."""
    return dict(row).get('semantic_key', '').startswith(('generic|', 'heritage|'))


def question_topics(row):
    key = dict(row).get('semantic_key', '')
    if key.startswith('matchday|'):
        # Yesterday's match: one per round, and never alongside another question on a recent match score.
        return {'matchday', 'match_score'} if key.endswith('|score') else {'matchday', 'first_goal'}
    if key.startswith('heritage|'):
        family = key.split('|')[2]
        # A trophy-manager question reveals a trophy, so it conflicts with both families.
        return {'honours', 'managers'} if '|trophy-manager|' in key else {family}
    if dict(row).get("semantic_key", "").startswith("generic|"):
        return {"club_trivia","player_biography"} if "|player-birth|" in row["semantic_key"] else {"club_trivia"}
    key=dict(row).get('semantic_key','')
    if key.startswith('v4bank|efl|'):
        family=key.split('|')[2]
        if family not in {'match_score','discipline','season_record','runs','player_scoring','cups','player_biography','player_appearances','league_finish','managers','transfers','careers','big_results'}:raise ValueError('Unknown sourced EFL question family')
        return {family}
    text=row["question_text"].lower()
    topics=set()
    if "high-scoring" in text: topics.add("high_scoring")
    if "score" in text or "goals" in text:
        # Player scoring records are a separate family from match score questions.
        if any(x in text for x in ("goalscorer","goal scorer","hat-trick")):
            topics.add("player_scoring")
        elif any(x in text for x in ("how many goals","score in","score for","score when","final score")):
            topics.add("match_score")
    if "first goal" in text or "scored first" in text: topics.add("first_goal")
    if any(x in text for x in ("league wins","league draws","league losses")): topics.add("season_record")
    if "manager" in text: topics.add("managers")
    if "transfer" in text: topics.add("transfers")
    if "attendance" in text: topics.add("attendance")
    if any(x in text for x in ("yellow card","red card","yellow-card","red-card","sent off")):
        topics.add("discipline")
    if "run" in text and ("continuous" in text or "longest" in text): topics.add("runs")
    if any(x in text for x in ("how far","knocked","trophy","trophies")):
        topics.add("cups")
    if not topics:
        raise ValueError("Unclassified question type: "+row["question_text"])
    return topics

def _select_varied_first(bank, fresh, count=4):
    if banned_question(fresh):
        raise ValueError('First-scoring team questions are prohibited')
    generic = next((q for q in bank if is_trivia(q) and q["id"] != fresh["id"]), None)
    if generic is None:
        raise RuntimeError("No eligible club-trivia question available")
    used = question_topics(fresh) | question_topics(generic)
    matches = match_keys(fresh) | match_keys(generic)
    count -= 1
    candidates = []
    signatures = set()
    for row in bank:
        if banned_question(row) or row['id'] == generic['id']:
            continue
        topics = frozenset(question_topics(row))
        keys = frozenset(match_keys(row))
        signature = (topics, keys)
        if topics & used or keys & matches or signature in signatures:
            continue
        signatures.add(signature)
        candidates.append((row, topics, keys))
    heritage_cap = 1  # at most one heritage question besides the trivia slot
    def search(start, chosen, seen, seen_matches):
        if len(chosen) == count:
            return chosen
        if sum(1 for c in chosen if dict(c).get('semantic_key', '').startswith('heritage|')) > heritage_cap:
            return None
        # A sparse bank cannot supply three different families from two
        # types, however many date variants it contains. Prune before DFS.
        available={topics for _,topics,keys in candidates[start:] if not topics & seen and not keys & seen_matches}
        if len(available)<count-len(chosen):return None
        for i in range(start, len(candidates)):
            row, topics, keys = candidates[i]
            if not topics & seen and not keys & seen_matches:
                result = search(i + 1, chosen + [row], seen | topics, seen_matches | keys)
                if result is not None:
                    return result
        return None
    result = search(0, [], used, matches)
    if result is None:
        raise RuntimeError('No round satisfies question-family and match uniqueness')
    return [generic, *result]


def validate_round(rows):
    seen = set()
    matches = set()
    for row in rows:
        if banned_question(row):
            raise ValueError('First-scoring team questions are prohibited')
        topics = question_topics(row)
        keys = match_keys(row)
        if seen & topics:
            raise ValueError('Repeated question family: ' + ', '.join(sorted(seen & topics)))
        if matches & keys:
            raise ValueError('Repeated match: ' + ', '.join(sorted(matches & keys)))
        seen.update(topics)
        matches.update(keys)



def select_varied(bank, fresh, count=4):
    generics=[q for q in bank if is_trivia(q) and q['id']!=fresh['id']]
    error=None
    for generic in generics:
        # One trivia/heritage slot, plus at most one more heritage question among the other three.
        candidates=[generic]+[q for q in bank if not dict(q).get('semantic_key','').startswith('generic|') and q['id']!=generic['id']]
        try:return _select_varied_first(candidates,fresh,count)
        except (RuntimeError,ValueError) as exc:error=exc
    raise RuntimeError(str(error or 'No eligible club-trivia question available'))
