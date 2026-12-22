<?php
declare(strict_types=1);
// Robots (search engines, link previews, automated browsers) never count in the stats. One list for every counter.
// CUBOT is a make of phone, so its owners still count.
function cdf_is_robot(?string $agent=null): bool {
    $agent??=(string)($_SERVER['HTTP_USER_AGENT']??'');
    return trim($agent)===''||(bool)preg_match('/(?<!cu)bot|crawl|spider|slurp|headless|lighthouse|GoogleOther|Google-|-Google|bingpreview|facebookexternalhit|phantomjs|python-|curl\/|wget/i',$agent);
}
