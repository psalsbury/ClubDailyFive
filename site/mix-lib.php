<?php
// League-wide daily quizzes: five questions about five different clubs, so fans of any club can play the same round.
// Shared helpers only: this file does nothing when requested directly.
declare(strict_types=1);
if (realpath((string)($_SERVER['SCRIPT_FILENAME'] ?? '')) === __FILE__) { http_response_code(404); exit; }

const CDF_MIX_SINCE = 1995; // neutrals get modern football; club rounds cover the older history

/** @return array<string,array{id:int,slug:string,name:string,accent:string,logo_path:string,league:string,mix:bool}> */
function cdf_mixes(): array {
    $m = [];
    foreach (['premier-league' => 'Premier League', 'championship' => 'Championship'] as $slug => $name)
        $m[$slug] = ['id' => 0, 'slug' => $slug, 'name' => $name, 'accent' => '#ffcc33', 'logo_path' => '/assets/five.svg', 'league' => $slug, 'mix' => true];
    return $m;
}

function cdf_quiz_path(string $slug): string {
    return isset(cdf_mixes()[$slug]) ? '/' . $slug . '-quiz' : '/daily-five/' . $slug;
}

/** Today's (or a past day's) five questions. A round is chosen once, on its first visit, then kept. */
function cdf_mix_round(PDO $db, string $league, string $date, bool $create = true): array {
    if (!isset(cdf_mixes()[$league])) return [];
    $db->exec('CREATE TABLE IF NOT EXISTS mix_rounds(league TEXT NOT NULL, quiz_date TEXT NOT NULL, position INTEGER NOT NULL, question_id INTEGER NOT NULL, PRIMARY KEY(league,quiz_date,position)) WITHOUT ROWID');
    $rows = cdf_mix_read($db, $league, $date);
    if (count($rows) === 5 || !$create) return $rows;
    $db->exec('BEGIN IMMEDIATE');
    try {
        if (count(cdf_mix_read($db, $league, $date)) !== 5) {
            $ids = cdf_mix_choose($db, $league, $date);
            if (count($ids) === 5) {
                $db->prepare('DELETE FROM mix_rounds WHERE league=? AND quiz_date=?')->execute([$league, $date]);
                $in = $db->prepare('INSERT INTO mix_rounds(league,quiz_date,position,question_id) VALUES(?,?,?,?)');
                foreach ($ids as $i => $id) $in->execute([$league, $date, $i + 1, $id]);
            }
        }
        $db->exec('COMMIT');
    } catch (Throwable $e) { $db->exec('ROLLBACK'); throw $e; }
    return cdf_mix_read($db, $league, $date);
}

function cdf_mix_read(PDO $db, string $league, string $date): array {
    $s = $db->prepare('SELECT q.id,q.semantic_key,q.question_text,q.options_json,q.correct_index,q.explanation,q.source_url,q.source_label,m.position
        FROM mix_rounds m JOIN questions q ON q.id=m.question_id WHERE m.league=? AND m.quiz_date=? ORDER BY m.position');
    $s->execute([$league, $date]);
    return $s->fetchAll(PDO::FETCH_ASSOC);
}

/** One question per slot, each about a different club; nothing from the clubs' own recent rounds or this quiz's last 60 days. */
function cdf_mix_choose(PDO $db, string $league, string $date): array {
    $slots = [
        ['%manager at the start of the%', '%was appointed%manager in%'],
        ["%'s top goalscorer in the%", '%scored a hat-trick%'],
        ['%Which player commanded%'],
        ['%how many times had%', '%manager when they won%', '%beat in the%final%'],
        ['%Which team knocked%', '%How far did%'],
    ];
    if ($league === 'championship') $slots = [ // that question bank has different kinds of question
        ['%manager at the start of the%', '%was appointed%manager in%'],
        ['%top league goalscorer in the%', '%hat-trick for%'],
        ['Which club did%'],
        ['%how many times had%', '%In which season did% win %', '%In which year did% win %', '%manager when they won%', '%beat in the%final%', 'In which of these seasons%'],
        ['%players also played for%', '%Which team knocked%', '%biggest league win%'],
    ];
    $day = new DateTimeImmutable($date);
    $s = $db->prepare("SELECT q.id,q.club_id,q.semantic_key,q.question_text FROM questions q JOIN clubs c ON c.id=q.club_id
        WHERE q.status='reviewed' AND c.active=1 AND c.league=:league
        AND q.id NOT IN (SELECT question_id FROM daily_questions WHERE quiz_date>=:recent AND quiz_date<=:day)
        AND q.id NOT IN (SELECT question_id FROM mix_rounds WHERE quiz_date>=:used AND quiz_date<:day)");
    $s->execute([':league' => $league, ':recent' => $day->modify('-2 days')->format('Y-m-d'), ':day' => $date, ':used' => $day->modify('-60 days')->format('Y-m-d')]);
    $matchday = []; $pool = array_fill(0, 5, []);
    $weekAgo = $day->modify('-6 days')->format('Y-m-d');
    foreach ($s as $q) {
        $text = (string)$q['question_text']; $k = explode('|', (string)$q['semantic_key']);
        if ($k[0] === 'matchday') { if (($k[2] ?? '') >= $weekAgo && ($k[2] ?? '') < $date) $matchday[] = $q; continue; }
        if (preg_match('/\b(1[89]\d\d|20\d\d)\b/', $text, $y) && (int)$y[1] < CDF_MIX_SINCE) continue;
        foreach ($slots as $i => $likes) foreach ($likes as $like)
            if (preg_match('/^' . str_replace('%', '.*', preg_quote($like, '/')) . '$/u', $text)) { $pool[$i][] = $q; break; }
    }
    if ($matchday) array_unshift($pool, $matchday) && array_pop($pool);
    $ids = []; $clubs = [];
    foreach ($pool as $i => $list) {
        usort($list, fn($a, $b) => strcmp(md5("$date|$league|$i|{$a['id']}"), md5("$date|$league|$i|{$b['id']}")));
        foreach ($list as $q) if (!isset($clubs[$q['club_id']]) && !in_array((int)$q['id'], $ids, true)) { $ids[] = (int)$q['id']; $clubs[$q['club_id']] = true; break; }
    }
    return $ids;
}
