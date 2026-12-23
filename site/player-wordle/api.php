<?php
declare(strict_types=1);date_default_timezone_set('Europe/London');require_once dirname(__DIR__).'/is-robot.php';header('Content-Type: application/json');header('Cache-Control: no-store, no-cache, must-revalidate, max-age=0');
$db=new PDO('sqlite:/var/lib/clubdailyfive/player-wordle/game.sqlite3');$db->setAttribute(PDO::ATTR_ERRMODE,PDO::ERRMODE_EXCEPTION);
$db->exec('PRAGMA busy_timeout=5000');
/* Close every SELECT before writing: an open cursor keeps a read snapshot, and SQLite then refuses the
 * write instantly ("database is locked") if another request committed in between (e.g. diagnostics.php
 * on page load). Stats are best-effort counts, so a failed count never blocks the game or the answer. */
function pwCount(PDO $db,string $sql,array $args):void{if(cdf_is_robot())return;try{$db->prepare($sql)->execute($args);}catch(Throwable $e){error_log('player-wordle stats write failed: '.$e->getMessage());}}
const PW_PLAIN=['á'=>'a','à'=>'a','â'=>'a','ä'=>'a','ã'=>'a','å'=>'a','ă'=>'a','ą'=>'a','æ'=>'ae','ç'=>'c','ć'=>'c','č'=>'c','ď'=>'d','đ'=>'d','ð'=>'d','é'=>'e','è'=>'e','ê'=>'e','ë'=>'e','ě'=>'e','ę'=>'e','ė'=>'e','ğ'=>'g','í'=>'i','ì'=>'i','î'=>'i','ï'=>'i','ı'=>'i','ł'=>'l','ľ'=>'l','ñ'=>'n','ń'=>'n','ň'=>'n','ó'=>'o','ò'=>'o','ô'=>'o','ö'=>'o','õ'=>'o','ø'=>'o','ő'=>'o','œ'=>'oe','ř'=>'r','ś'=>'s','š'=>'s','ş'=>'s','ș'=>'s','ß'=>'ss','ť'=>'t','ţ'=>'t','ț'=>'t','ú'=>'u','ù'=>'u','û'=>'u','ü'=>'u','ů'=>'u','ű'=>'u','ý'=>'y','ÿ'=>'y','ź'=>'z','ż'=>'z','ž'=>'z','Á'=>'a','À'=>'a','Â'=>'a','Ä'=>'a','Å'=>'a','Æ'=>'ae','Ç'=>'c','Ć'=>'c','Č'=>'c','Đ'=>'d','É'=>'e','È'=>'e','Ê'=>'e','Í'=>'i','İ'=>'i','Ł'=>'l','Ñ'=>'n','Ó'=>'o','Ô'=>'o','Ö'=>'o','Ø'=>'o','Ś'=>'s','Š'=>'s','Ş'=>'s','Ș'=>'s','Ú'=>'u','Ü'=>'u','Ý'=>'y','Ż'=>'z','Ž'=>'z','’'=>"'"];
$action=$_GET['action']??'';$slug=preg_replace('/[^a-z0-9-]/','',$_GET['club']??'');$cq=$db->prepare("SELECT id FROM clubs WHERE slug=?");$cq->execute([$slug]);$cid=(int)$cq->fetchColumn();$cq->closeCursor();if(!$cid){http_response_code(404);echo'{}';exit;}
if($action==='suggest'){
 // Accents don't matter ("ozil" finds Özil), and names with a word starting that way come first.
 $plain=fn(string $s):string=>strtolower(strtr($s,PW_PLAIN));$term=$plain(trim((string)($_GET['q']??'')));$hits=[];
 if($term!==''){$q=$db->prepare("SELECT id,name FROM players WHERE club_id=? ORDER BY name");$q->execute([$cid]);
  foreach($q->fetchAll(PDO::FETCH_ASSOC) as $r){$n=$plain($r['name']);$at=strpos($n,$term);if($at===false)continue;$hits[]=[preg_match('/(^|[ \'-])'.preg_quote($term,'/').'/',$n)?0:1,$r];}
  usort($hits,fn($a,$b)=>$a[0]<=>$b[0]);}
 echo json_encode(array_column(array_slice($hits,0,8),1));exit;}
if($action==='start'){$d=date('Y-m-d');pwCount($db,"INSERT INTO aggregate_stats(stat_date,club_id,started) VALUES(?,?,1) ON CONFLICT(stat_date,club_id) DO UPDATE SET started=started+1",[$d,$cid]);echo'{"ok":true}';exit;}
if($action==='guess'){
 $pid=(int)($_GET['player']??0);$d=date('Y-m-d');$q=$db->prepare("SELECT p.* FROM daily_game g JOIN players p ON p.id=g.player_id WHERE g.game_date=? AND g.club_id=?");$q->execute([$d,$cid]);$t=$q->fetch(PDO::FETCH_ASSOC);
 $q=$db->prepare("SELECT * FROM players WHERE id=? AND club_id=?");$q->execute([$pid,$cid]);$p=$q->fetch(PDO::FETCH_ASSOC);if(!$t||!$p){http_response_code(400);echo'{}';exit;}
 function mark($exact,$amber){return $exact?'green':($amber?'amber':'miss');}
 $m=['debut_age'=>mark($p['debut_age']==$t['debut_age'],abs($p['debut_age']-$t['debut_age'])<=2),'position'=>mark($p['position']==$t['position'],abs($p['position_rank']-$t['position_rank'])==1),
 'nationality'=>mark($p['nationality']==$t['nationality'],$p['continent']==$t['continent']),'debut_year'=>mark($p['debut_year']==$t['debut_year'],abs($p['debut_year']-$t['debut_year'])<=2),
 'prior_clubs'=>mark($p['prior_clubs']==$t['prior_clubs'],abs($p['prior_clubs']-$t['prior_clubs'])<=1)];
 echo json_encode(['correct'=>$p['id']==$t['id'],'name'=>$p['name'],'values'=>['debut_age'=>$p['debut_age'],'position'=>$p['position'],'nationality'=>$p['nationality'],'debut_year'=>$p['debut_year'],'prior_clubs'=>$p['prior_clubs']],'marks'=>$m,'continent'=>$p['continent'],
  'dir'=>['debut_age'=>$t['debut_age']<=>$p['debut_age'],'debut_year'=>$t['debut_year']<=>$p['debut_year'],'prior_clubs'=>$t['prior_clubs']<=>$p['prior_clubs']]]);exit;}
if($action==='hint'){$q=$db->prepare("SELECT p.name FROM daily_game g JOIN players p ON p.id=g.player_id WHERE g.game_date=? AND g.club_id=?");$q->execute([date('Y-m-d'),$cid]);
 preg_match_all('/(?:^|[ -])(.)/u',(string)$q->fetchColumn(),$i);echo json_encode(['initials'=>implode(' ',$i[1])],JSON_UNESCAPED_UNICODE);exit;}
if($action==='answer'){$d=date('Y-m-d');$q=$db->prepare("SELECT p.name,p.debut_age,p.position,p.nationality,p.debut_year,p.prior_clubs FROM daily_game g JOIN players p ON p.id=g.player_id WHERE g.game_date=? AND g.club_id=?");$q->execute([$d,$cid]);$answer=$q->fetch(PDO::FETCH_ASSOC);if(!$answer){http_response_code(404);echo'{}';exit;}echo json_encode(['answer'=>$answer['name'],'values'=>['debut_age'=>$answer['debut_age'],'position'=>$answer['position'],'nationality'=>$answer['nationality'],'debut_year'=>$answer['debut_year'],'prior_clubs'=>$answer['prior_clubs']]]);exit;}
if($action==='finish'){$won=($_GET['won']??'0')==='1'?1:0;$guesses=max(1,min(5,(int)($_GET['guesses']??5)));$d=date('Y-m-d');pwCount($db,"INSERT INTO aggregate_stats(stat_date,club_id,completed,won,guesses_total) VALUES(?,?,1,?,?) ON CONFLICT(stat_date,club_id) DO UPDATE SET completed=completed+1,won=won+excluded.won,guesses_total=guesses_total+excluded.guesses_total",[$d,$cid,$won,$guesses]);$q=$db->prepare("SELECT p.name,p.debut_age,p.position,p.nationality,p.debut_year,p.prior_clubs FROM daily_game g JOIN players p ON p.id=g.player_id WHERE g.game_date=? AND g.club_id=?");$q->execute([$d,$cid]);$answer=$q->fetch(PDO::FETCH_ASSOC);echo json_encode(['answer'=>$answer['name'],'values'=>['debut_age'=>$answer['debut_age'],'position'=>$answer['position'],'nationality'=>$answer['nationality'],'debut_year'=>$answer['debut_year'],'prior_clubs'=>$answer['prior_clubs']]]);exit;}
echo'{}';