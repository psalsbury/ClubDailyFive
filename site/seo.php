<?php
declare(strict_types=1);
date_default_timezone_set('Europe/London');
const ARCHIVE_SIZE = 20; // past questions with answers on each club page
function h(string $v): string { return htmlspecialchars($v, ENT_QUOTES, 'UTF-8'); }
function playerSlug(string $slug): string {
    return ['coventry-city'=>'coventry','hull-city'=>'hull','ipswich-town'=>'ipswich','leeds-united'=>'leeds','manchester-city'=>'man-city','manchester-united'=>'man-utd','newcastle-united'=>'newcastle','tottenham-hotspur'=>'tottenham'][$slug] ?? $slug;
}
$pdo = new PDO('sqlite:' . (getenv('CDF_DB') ?: '/var/lib/clubdailyfive/clubquiz.sqlite'), null, null, [PDO::ATTR_ERRMODE => PDO::ERRMODE_EXCEPTION]);
$clubs = $pdo->query("SELECT id,slug,name,logo_path,league FROM clubs WHERE active=1 ORDER BY name")->fetchAll(PDO::FETCH_ASSOC);
$type = (string)($_GET['type'] ?? '');
if ($type === 'daily' || $type === 'wordle') {
    header('Location: '.($type==='daily'?'/daily-football-quiz':'/player-wordle-game'), true, 301);
    exit;
}
$slug = preg_replace('/[^a-z0-9-]/', '', strtolower((string)($_GET['club'] ?? '')));
$club = null;
foreach ($clubs as $candidate) if ($candidate['slug'] === $slug) $club = $candidate;
$profileFile = __DIR__.'/club_profiles.json';
$profiles = is_file($profileFile) ? json_decode((string)file_get_contents($profileFile), true) : [];
$profile = $club ? ($profiles[$club['slug']] ?? null) : null;
$wordleReady = false;
if ($club) {
    $wordleDb = new PDO('sqlite:/var/lib/clubdailyfive/player-wordle/game.sqlite3', null, null, [PDO::ATTR_ERRMODE => PDO::ERRMODE_EXCEPTION]);
    $ready = $wordleDb->prepare('SELECT 1 FROM daily_game d JOIN clubs c ON c.id=d.club_id WHERE c.slug=? AND d.game_date=?');
    $ready->execute([playerSlug($club['slug']),date('Y-m-d')]);
    $wordleReady = (bool)$ready->fetchColumn();
}
// Names supporters search for alongside "quiz" (Wolves quiz, Spurs quiz, QPR quiz).
$fanNames = ['arsenal'=>'Gunners','aston-villa'=>'Villa','birmingham-city'=>'Blues','blackburn-rovers'=>'Rovers','bolton-wanderers'=>'Trotters','bournemouth'=>'Cherries','brentford'=>'Bees','brighton'=>'Seagulls','bristol-city'=>'Robins','burnley'=>'Clarets','cardiff-city'=>'Bluebirds','charlton-athletic'=>'Addicks','chelsea'=>'Blues','coventry-city'=>'Sky Blues','crystal-palace'=>'Palace','derby-county'=>'Rams','everton'=>'Toffees','fulham'=>'Cottagers','hull-city'=>'Tigers','ipswich-town'=>'Tractor Boys','leeds-united'=>'Leeds','lincoln-city'=>'Imps','liverpool'=>'Reds','manchester-city'=>'Man City','manchester-united'=>'Man Utd','middlesbrough'=>'Boro','millwall'=>'Lions','newcastle-united'=>'Toon','norwich-city'=>'Canaries','nottingham-forest'=>'Forest','portsmouth'=>'Pompey','preston-north-end'=>'PNE','queens-park-rangers'=>'QPR','sheffield-united'=>'Blades','southampton'=>'Saints','stoke-city'=>'Potters','sunderland'=>'Black Cats','swansea-city'=>'Swans','tottenham-hotspur'=>'Spurs','watford'=>'Hornets','west-bromwich-albion'=>'West Brom','west-ham-united'=>'Hammers','wolverhampton-wanderers'=>'Wolves','wrexham'=>'Red Dragons'];
// The previous finished round, then earlier questions up to ARCHIVE_SIZE, answers included. The round
// currently being played (today's, or the newest complete one) is never shown.
$archive = [];
if ($club) {
    $today = date('Y-m-d');
    $live = $pdo->prepare('SELECT quiz_date FROM daily_questions WHERE club_id=? AND quiz_date<=? GROUP BY quiz_date HAVING COUNT(*)=5 ORDER BY quiz_date DESC LIMIT 1');
    $live->execute([(int)$club['id'], $today]);
    $liveDate = (string)($live->fetchColumn() ?: $today);
    $past = $pdo->prepare("SELECT dq.quiz_date,q.id,q.question_text,q.options_json,q.correct_index,q.explanation,q.source_url,q.source_label
        FROM daily_questions dq JOIN questions q ON q.id=dq.question_id
        WHERE dq.club_id=? AND q.status<>'retired' AND dq.quiz_date=(SELECT quiz_date FROM daily_questions WHERE club_id=? AND quiz_date<? GROUP BY quiz_date HAVING COUNT(*)=5 ORDER BY quiz_date DESC LIMIT 1)
        ORDER BY dq.quiz_date DESC,dq.position");
    $past->execute([(int)$club['id'], (int)$club['id'], $liveDate]);
    $seen = [];
    // The same wording can come back with other options, so compare the words too.
    $used = $pdo->prepare('SELECT q.question_text FROM daily_questions dq JOIN questions q ON q.id=dq.question_id WHERE dq.club_id=? AND dq.quiz_date>=?');
    $used->execute([(int)$club['id'], $liveDate]);
    $asked = array_flip($used->fetchAll(PDO::FETCH_COLUMN));
    foreach ($past->fetchAll(PDO::FETCH_ASSOC) as $row) {
        $options = json_decode((string)$row['options_json'], true);
        if (isset($asked[$row['question_text']]) || isset($seen[$row['id']]) || !is_array($options) || !isset($options[(int)$row['correct_index']])) continue;
        $seen[$row['id']] = $asked[$row['question_text']] = true;
        $row['options'] = $options;
        $archive[$row['quiz_date']][] = $row;
    }
    // Older questions already asked, newest first. Left out: anything in the live or a coming round, match-week
    // questions, dull statistics (as DULL in agent/question_variety.py) and too many that start the same way.
    $older = $pdo->prepare("SELECT q.id,q.question_text,q.options_json,q.correct_index,q.explanation,q.source_url,q.source_label
        FROM daily_questions dq JOIN questions q ON q.id=dq.question_id
        WHERE dq.club_id=? AND dq.quiz_date<? AND q.status<>'retired' AND q.question_kind='history' AND q.semantic_key NOT LIKE '%|player-birth|%'
        AND q.id NOT IN (SELECT question_id FROM daily_questions WHERE club_id=? AND quiz_date>=?)
        GROUP BY q.id ORDER BY MAX(dq.quiz_date) DESC,q.id LIMIT 400");
    $older->execute([(int)$club['id'], $liveDate, (int)$club['id'], $liveDate]);
    $starts = []; $olderRows = $older->fetchAll(PDO::FETCH_ASSOC);
    $dull = $pdo->query("SELECT id FROM questions WHERE club_id=".(int)$club['id']." AND (semantic_key LIKE 'v4bank|efl|match_score|%' OR semantic_key LIKE 'v4bank|efl|discipline|%' OR semantic_key LIKE 'v4bank|efl|player_appearances|%' OR semantic_key LIKE 'v4bank|efl|player_biography|%' OR semantic_key LIKE 'v4bank|efl|season_record|%' OR semantic_key LIKE 'v4bank|efl|runs|%')")->fetchAll(PDO::FETCH_COLUMN);
    $dull = array_flip($dull);
    foreach ([3, 99] as $limit) foreach ($olderRows as $row) {
        if (count($seen) >= ARCHIVE_SIZE) break;
        $options = json_decode((string)$row['options_json'], true);
        if (isset($asked[$row['question_text']]) || isset($seen[$row['id']]) || isset($dull[$row['id']]) || !is_array($options) || !isset($options[(int)$row['correct_index']])) continue;
        $start = implode(' ', array_slice(explode(' ', str_replace([$club['name']."'s", $club['name']], '', (string)$row['question_text'])), 0, 4));
        if (($starts[$start] = ($starts[$start] ?? 0) + 1) > $limit) continue;
        $seen[$row['id']] = $asked[$row['question_text']] = true;
        $row['options'] = $options;
        $archive['older'][] = $row;
    }
}
// Question 1 of the live round, without its answer, so visitors can start playing here.
$first = null;
if ($club) {
    $f = $pdo->prepare('SELECT q.id,q.question_text,q.options_json FROM daily_questions dq JOIN questions q ON q.id=dq.question_id WHERE dq.club_id=? AND dq.quiz_date=? AND dq.position=1');
    $f->execute([(int)$club['id'], $liveDate]);
    $first = $f->fetch(PDO::FETCH_ASSOC) ?: null;
}
$archiveCount = array_sum(array_map('count', $archive));
$leagueNames = ['premier-league'=>'Premier League','championship'=>'Championship'];
$facts = [
 'arsenal'=>'Test your knowledge of Arsenal players, managers, trophies and memorable matches from Highbury to the Emirates era.',
 'aston-villa'=>'Explore Aston Villa history, European success, famous players and memorable matches from Villa Park.',
 'bournemouth'=>'Challenge yourself on AFC Bournemouth’s rise, managers, players and landmark matches.',
 'brentford'=>'Test your Brentford knowledge across Griffin Park, the Community Stadium, players and recent seasons.',
 'brighton'=>'Explore Brighton & Hove Albion players, managers, promotions and memorable matches.',
 'chelsea'=>'Challenge yourself on Chelsea trophies, managers, transfers, players and Stamford Bridge history.',
 'coventry-city'=>'Test your knowledge of Coventry City history, cup runs, famous players and memorable matches.',
 'crystal-palace'=>'Explore Crystal Palace players, managers, Selhurst Park moments and club history.',
 'everton'=>'Challenge yourself on Everton trophies, Goodison Park, famous players and historic matches.',
 'fulham'=>'Test your Fulham knowledge across Craven Cottage, players, managers and memorable seasons.',
 'hull-city'=>'Explore Hull City promotions, cup runs, managers, players and memorable matches.',
 'ipswich-town'=>'Challenge yourself on Ipswich Town’s league, FA Cup and European history and famous figures.',
 'leeds-united'=>'Test your knowledge of Leeds United players, managers, trophies and Elland Road history.',
 'liverpool'=>'Explore Liverpool trophies, European nights, managers, players and iconic Anfield matches.',
 'manchester-city'=>'Challenge yourself on Manchester City history, trophies, record-breaking teams and famous players.',
 'manchester-united'=>'Test your Manchester United knowledge across managers, trophies, players and Old Trafford history.',
 'newcastle-united'=>'Explore Newcastle United players, managers, St James’ Park and memorable matches.',
 'nottingham-forest'=>'Challenge yourself on Nottingham Forest’s European triumphs, managers, players and City Ground history.',
 'sunderland'=>'Test your Sunderland knowledge across Roker Park, the Stadium of Light, players and famous matches.',
 'tottenham-hotspur'=>'Explore Tottenham Hotspur trophies, managers, players and memorable matches from across the decades.',
];
if ($type === 'club' && !$club) { http_response_code(404); $type = 'missing'; }
if ($type === 'club') {
    $fanName = $fanNames[$club['slug']] ?? '';
    $title = $club['name'].' Quiz – Daily Questions & Answers | ClubDailyFive';
    $description = 'Free '.$club['name'].' quiz with five new questions every day'.($archiveCount ? ', plus '.$archiveCount.' past questions with answers' : '').'.';
    // Add a whole closing sentence only when it fits; never cut one off mid-way.
    foreach ([$fanName !== '' ? 'Test your '.$fanName.' knowledge.' : '', 'Free to play, no sign-up.'] as $extra) {
        if ($extra !== '' && strlen($description.' '.$extra) <= 158) { $description .= ' '.$extra; break; }
    }
    $canonical = 'https://clubdailyfive.com/clubs/'.$club['slug'];
    $heading = $club['name'].' Quiz';
 } else {
    $title = 'Club Not Found | ClubDailyFive';
    $description = 'Choose an available football club to play Daily Five or Player Wordle.';
    $canonical = 'https://clubdailyfive.com/';
    $heading = 'Club not found';
}

$jsonLd = ['@context'=>'https://schema.org','@type'=>'WebPage','name'=>$title,'url'=>$canonical,'description'=>$description,'inLanguage'=>'en-GB','isPartOf'=>['@type'=>'WebSite','name'=>'ClubDailyFive','url'=>'https://clubdailyfive.com/']];
if ($profile && $type==='club') {
    $jsonLd['about'] = ['@type'=>'SportsTeam','name'=>$club['name']];
    $jsonLd['citation'] = $profile['source_url'];
    $jsonLd['dateModified'] = $profile['checked_at'];
}
if ($type==='club') {
    if ($archive) $jsonLd['dateModified'] = max(array_filter(array_keys($archive), fn($d) => $d !== 'older') ?: [$today]);
    $jsonLd['breadcrumb'] = ['@type'=>'BreadcrumbList','itemListElement'=>[
        ['@type'=>'ListItem','position'=>1,'name'=>'Home','item'=>'https://clubdailyfive.com/'],
        ['@type'=>'ListItem','position'=>2,'name'=>$heading,'item'=>$canonical]]];
}
?>
<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover"><meta name="theme-color" content="#07101e"><link rel="icon" href="/assets/favicon.svg" type="image/svg+xml"><link rel="canonical" href="<?=h($canonical)?>"><title><?=h($title)?></title><meta name="description" content="<?=h($description)?>"><meta property="og:type" content="website"><meta property="og:title" content="<?=h($title)?>"><meta property="og:description" content="<?=h($description)?>"><meta property="og:url" content="<?=h($canonical)?>"><meta property="og:image" content="https://clubdailyfive.com/assets/<?=$type==='club'?'og/'.h($club['slug']).'.jpg':'games/og-games.jpg'?>"><meta property="og:image:width" content="1200"><meta property="og:image:height" content="630"><meta name="twitter:card" content="summary_large_image"><script type="application/ld+json"><?=json_encode($jsonLd,JSON_UNESCAPED_SLASHES|JSON_UNESCAPED_UNICODE)?></script>
<style>:root{--ink:#f7f8fc;--muted:#a9b2c4;--panel:#111c31;--line:#273650;--accent:#38d879;--blue:#54a8ff;--bg:#07101e}*{box-sizing:border-box}body{margin:0;background:radial-gradient(circle at 80% -10%,rgba(56,216,121,.16),transparent 36rem),var(--bg);color:var(--ink);font-family:Inter,system-ui,sans-serif}.wrap{width:min(980px,calc(100% - 28px));margin:auto}.top{display:flex;align-items:center;justify-content:space-between;padding:20px 0}.brand img{display:block;width:min(450px,72vw);height:auto}.crumbs{font-size:.8rem;color:var(--muted)}.crumbs a{color:var(--muted)}.hero{text-align:center;padding:38px 0 26px}.hero-logo{width:110px;height:110px;object-fit:contain}.eyebrow{color:var(--accent);font-size:.75rem;font-weight:900;letter-spacing:.13em;text-transform:uppercase}.hero h1{font-size:clamp(2.4rem,8vw,5rem);line-height:.96;letter-spacing:-.055em;margin:.2em 0}.hero p{max-width:700px;margin:14px auto;color:var(--muted);font-size:1.08rem;line-height:1.65}.games{display:grid;grid-template-columns:1fr 1fr;gap:16px;margin:18px 0 34px}.game{border:1px solid var(--line);border-radius:20px;background:rgba(17,28,49,.9);padding:24px}.game h2{font-size:1.6rem;margin:0 0 8px}.game p{color:var(--muted);line-height:1.55}.button{display:inline-flex;margin-top:10px;padding:13px 17px;border-radius:11px;background:var(--accent);color:#062014;text-decoration:none;font-weight:900}.wordle .button{background:var(--blue);color:#061323}.content{border-top:1px solid var(--line);padding:28px 0}.content h2{font-size:1.7rem}.content p,.content li{color:var(--muted);line-height:1.7}.clubs{display:grid;grid-template-columns:repeat(4,1fr);gap:8px}.club{display:flex;align-items:center;gap:8px;padding:10px;border:1px solid var(--line);border-radius:12px;color:var(--ink);text-decoration:none;background:rgba(17,28,49,.7);font-size:.82rem;font-weight:750}.club img{width:34px;height:34px;object-fit:contain}.foot{text-align:center;color:#778399;font-size:.76rem;padding:28px 0}.foot a{color:#a9b2c4;margin:0 7px}@media(max-width:650px){.games{grid-template-columns:1fr}.clubs{grid-template-columns:repeat(2,1fr)}.hero{padding-top:20px}.hero p{font-size:.96rem}.top{padding:14px 0}}.club-history{padding:26px 0;border-top:1px solid var(--line)}.club-history h2{font-size:1.65rem;margin:0 0 14px}.club-history>p{color:var(--muted);line-height:1.75;max-width:800px}.club-facts{display:grid;grid-template-columns:repeat(auto-fit,minmax(180px,1fr));gap:12px;margin:22px 0}.club-facts>div{padding:15px 18px;background:var(--panel);border:1px solid var(--line);border-radius:12px}.club-facts dt{font-size:.75rem;color:var(--muted);margin-bottom:6px}.club-facts dd{margin:0;font-weight:750;overflow-wrap:anywhere}.profile-source{font-size:.8rem}.profile-source a{color:var(--muted);text-underline-offset:3px}.preparing{display:inline-block;font-size:.85rem;color:#ffcc33;border:1px solid var(--line);border-radius:9px;padding:10px 13px;margin-top:10px}.button:focus-visible,a:focus-visible{outline:2px solid #ffcc33;outline-offset:4px}@media(max-width:650px){.club-facts{grid-template-columns:1fr}.club-history{padding:22px 0}}.qa{padding:26px 0;border-top:1px solid var(--line)}.qa h2{font-size:1.65rem;margin:0 0 10px}.qa-intro{color:var(--muted);line-height:1.7}.qa-intro a,.qa-source a{color:var(--muted);text-underline-offset:3px}.qa h3{font-size:.8rem;color:var(--accent);letter-spacing:.1em;text-transform:uppercase;margin:26px 0 10px}.qa-list{margin:0;padding-left:1.6em}.qa-list>li{margin:0 0 14px;padding:14px 16px;background:var(--panel);border:1px solid var(--line);border-radius:12px}.qa-list>li::marker{color:var(--muted);font-weight:750}.qa-q{margin:0 0 8px;font-weight:750;line-height:1.45}.qa-options{display:flex;flex-wrap:wrap;gap:6px;margin:0 0 10px;padding:0;list-style:none}.qa-options li{padding:5px 10px;border:1px solid var(--line);border-radius:8px;color:var(--muted);font-size:.88rem}.qa details summary{cursor:pointer;color:var(--accent);font-weight:750;font-size:.88rem}.qa details p{margin:8px 0 0;color:var(--muted);line-height:1.6}.qa-source{display:block;font-size:.78rem;margin-top:4px}
a{color:#8fd8ff}.hero{padding:14px 0 22px}.hero-logo{width:72px;height:72px}.hero h1{font-size:clamp(2rem,7vw,3.6rem);margin:.1em 0 .3em}
.try{max-width:560px;margin:0 auto;padding:18px;border:1px solid var(--line);border-radius:18px;background:var(--panel);text-align:left}.try .eyebrow{letter-spacing:.06em}.try h2{font-size:1.25rem;line-height:1.3;margin:8px 0 14px}
.try-answers{display:grid;gap:8px}.try-answers a{display:flex;align-items:center;min-height:48px;padding:10px 14px;border:1px solid var(--line);border-radius:11px;background:#0b1628;color:var(--ink);text-decoration:none;font-weight:700}.try-answers a:hover,.try-answers a:focus-visible{border-color:var(--accent)}
.try-done{margin:0;color:var(--ink)!important;font-size:1.1rem!important;font-weight:750}
/* Monochrome club crests need light ink on the dark site background. */
img[src*="/assets/crests/derby-county.png"],img[src*="/assets/crests/swansea-city.png"]{filter:brightness(0) invert(1)}
</style><link rel="stylesheet" href="/assets/site-header.css?v=2"></head><body><main class="wrap"><header class="top site-header"><a class="brand" href="/"><img src="/assets/clubdailyfive-logo.svg?v=20261005" alt="ClubDailyFive.com" width="410" height="55"></a></header><nav class="crumbs" aria-label="Breadcrumb"><a href="/">Home</a> › <?=h($heading)?></nav>
<?php if ($type==='missing'): ?><section class="hero"><h1>Club not found</h1><p>Choose a game, then select an available club.</p><a class="button" href="/">Choose a game</a></section>
<?php elseif ($type==='club'): ?><section class="hero"><img class="hero-logo" src="<?=h($club['logo_path'])?>" alt="<?=h($club['name'])?> crest"><div class="eyebrow"><?=h($leagueNames[$club['league']] ?? 'Football')?> · Free daily quiz</div><h1><?=h($heading)?></h1><?php if ($first): ?><div class="try" id="tryQuiz" data-slug="<?=h($club['slug'])?>" data-name="<?=h($club['name'])?>" data-question="<?=(int)$first['id']?>" data-day="<?=date('Y-m-d')?>"><div class="eyebrow">Today’s quiz · Question 1 of 5</div><h2><?=h($first['question_text'])?></h2><div class="try-answers"><?php foreach (json_decode((string)$first['options_json'],true) as $n=>$option): ?><a href="/daily-five/<?=h($club['slug'])?>" data-choice="<?=(int)$n?>"><?=h((string)$option)?></a><?php endforeach ?></div></div><?php endif ?><p>Play the free <?=h($club['name'])?> quiz: five questions every day, with answers and explanations after each choice. <?=h($profile['intro'] ?? $facts[$club['slug']] ?? 'Test your knowledge of the club’s players, matches and history.')?></p></section><nav class="content" aria-label="Quiz sections"><a href="#qaTitle"><?=$archiveCount?> questions with answers</a> · <a href="#quizHelp">How the daily quiz works</a></nav><section class="games"><article class="game"><h2><?=h($club['name'])?> Daily Five</h2><p>Answer five fresh questions covering club history, players, managers, matches, transfers, trophies and recent football.</p><a class="button" href="/daily-five/<?=h($club['slug'])?>">Play today’s <?=h($club['name'])?> quiz →</a></article><article class="game wordle"><h2><?=h($club['name'])?> Player Wordle</h2><?php if ($wordleReady): ?><p>Identify today’s mystery player in five guesses. Each attempt reveals clues to help narrow down the answer.</p><a class="button" href="/player-wordle/<?=h(playerSlug($club['slug']))?>">Play Player Wordle →</a><?php else: ?><p>We’re researching and checking <?=h($club['name'])?> player clues. Player Wordle will open when the verified bank is ready. You can play Daily Five now.</p><span class="preparing">Player bank in preparation</span><?php endif ?></article></section><?php if ($profile): ?><section class="club-history" aria-labelledby="clubHistory"><h2 id="clubHistory">The story behind the <?=h($club['name'])?> quiz</h2><p><?=h($profile['history'])?></p><dl class="club-facts"><?php foreach (['founded'=>'Founded','ground'=>'Home ground','nickname'=>'Nickname'] as $key=>$label): ?><?php $value=$profile['facts'][$key] ?? ''; if ($value && strpos($value,'.mw-')===false): ?><div><dt><?=h($label)?></dt><dd><?=h($value)?></dd></div><?php endif ?><?php endforeach ?></dl><p class="profile-source">Read more: <a href="<?=h($profile['source_url'])?>"><?=h($profile['source_label'])?></a></p></section><?php endif ?><?php if ($archive): $number = 1; ?><section class="qa" aria-labelledby="qaTitle"><h2 id="qaTitle"><?=h($club['name'])?> quiz with answers: <?=$archiveCount?> questions</h2><p class="qa-intro">Test yourself, then tap to see each answer. Today’s questions aren’t here: <a href="/daily-five/<?=h($club['slug'])?>">play today’s quiz</a>.</p><?php foreach ($archive as $date => $rows): ?><h3><?=$date==='older'?'More past questions':h((new DateTimeImmutable($date))->format('l j F Y'))?></h3><ol class="qa-list" start="<?=$number?>"><?php foreach ($rows as $q): $number++; $answer = (string)$q['options'][(int)$q['correct_index']]; $explanation = trim((string)$q['explanation']); ?><li><p class="qa-q"><?=h((string)$q['question_text'])?></p><ul class="qa-options"><?php foreach ($q['options'] as $option): ?><li><?=h((string)$option)?></li><?php endforeach ?></ul><details><summary>Show answer</summary><p><?php if (stripos($explanation, 'Answer:') !== 0): ?><strong>Answer: <?=h($answer)?>.</strong> <?php endif ?><?=h($explanation)?><?php if ($q['source_url'] !== ''): ?> <span class="qa-source">Source: <a href="<?=h((string)$q['source_url'])?>"><?=h((string)$q['source_label'])?></a></span><?php endif ?></p></details></li><?php endforeach ?></ol><?php endforeach ?></section><?php endif ?><section class="content"><h2>New <?=h($club['name'])?> challenges every day</h2><p>Daily Five draws on a sourced bank of club questions and recent match information. The quiz resets at midnight UK time, remembers your progress on this device and is free to play. <?php if ($wordleReady): ?>Player Wordle also provides a new mystery player each day from the club’s eligible player database.<?php endif ?></p><h2>Topics in the <?=h($club['name'])?> quiz</h2><ul><li>Historic and recent matches</li><li>Players, managers and leading scorers</li><li>Trophies and knockout competitions</li><li>Transfers, attendances and club records</li></ul></section><section class="content" id="quizHelp"><h2>How to take the <?=h($club['name'])?> quiz</h2><p>Play five multiple-choice questions and score one point for each correct answer. The answer and explanation appear after each choice. Finish the round to share your score, then return after midnight UK time for the next challenge.</p><h3>Can I practise with past questions?</h3><p>Yes. This page has <?=$archiveCount?> past questions, with answers hidden until you choose “Show answer”. Today’s round is left out so there are no spoilers.</p><h3>Do I need an account?</h3><p>No. The quiz is free and remembers daily progress and streaks in this browser. Clearing browser storage or changing devices can reset that local progress.</p><p><a class="button" href="/daily-five/<?=h($club['slug'])?>">Play the <?=h($club['name'])?> daily quiz →</a></p></section><section class="content more-clubs" aria-labelledby="moreClubs"><p><a class="button" href="/<?=h($club['league'])?>-quiz">Play the <?=h($leagueNames[$club['league']] ?? 'league')?> quiz →</a></p><h2 id="moreClubs">More <?=h($leagueNames[$club['league']] ?? 'club')?> quizzes</h2><div class="clubs"><?php foreach ($clubs as $c): if ($c['league'] !== $club['league'] || $c['slug'] === $club['slug']) continue; ?><a class="club" href="/clubs/<?=h($c['slug'])?>"><img src="<?=h($c['logo_path'])?>" alt="" width="34" height="34" loading="lazy"><span><?=h($c['name'])?> quiz</span></a><?php endforeach ?></div></section>
<?php endif ?>
<footer class="foot"><a href="/daily-football-quiz">Football quiz</a><a href="/player-wordle-game">Player Wordle</a><a href="/about">About</a><a href="/how-it-works">How it works</a><a href="/privacy">Privacy</a><a href="/contact">Contact</a><p>Independent supporter quiz. Not affiliated with or endorsed by the Premier League or any club.</p><p class="sistersite" style="margin:10px 0 0;font-size:12px;line-height:1.6;color:inherit">More football fun: <a href="https://predictioncomp.com/" style="color:inherit;text-decoration:underline;text-underline-offset:3px">PredictionComp</a> · predict Premier League scores &amp; beat the bots</p></footer></main><?php if ($first): ?><script>
(()=>{const box=document.getElementById('tryQuiz'),d=box.dataset;
 box.querySelectorAll('[data-choice]').forEach(a=>a.addEventListener('click',()=>{try{sessionStorage.setItem('cdf:first:'+d.slug,JSON.stringify({q:Number(d.question),i:Number(a.dataset.choice)}))}catch(e){}}));
 const done=()=>{try{const r=JSON.parse(localStorage.getItem('dailyfive:result:'+d.slug+':'+d.day)||'null');if(!r)return;box.innerHTML='<p class="try-done"></p><p><a class="button" href="/daily-five/'+d.slug+'">See your result →</a></p>';box.querySelector('.try-done').textContent='You scored '+r.score+'/5 on today’s '+d.name+' quiz.'}catch(e){}};
 done();window.addEventListener('pageshow',done)})();
</script><?php endif ?></body></html>
