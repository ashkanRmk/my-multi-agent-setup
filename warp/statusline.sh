#!/bin/bash
# Claude Code status line: three rows, left and right aligned, matched to the cmux mockup.
# Reads Claude's statusline JSON and local Git branch. Requires jq.

export LC_ALL=C.UTF-8
GIT_CACHE_SECONDS=5

command -v jq >/dev/null 2>&1 || { echo "statusline: jq not found"; exit 0; }
input=$(cat)

{ IFS= read -rd '' session; IFS= read -rd '' dir; IFS= read -rd '' transcript; } < <(
  jq -j '(.session_id // "none"), "\u0000", (.workspace.current_dir // .cwd // ""), "\u0000",
    (.transcript_path // ""), "\u0000"' <<<"$input" 2>/dev/null)

# --- git branch, cached per session and directory ---------------------------
git_branch() (
  unset "${!GIT_@}"
  git --no-optional-locks -C "$1" symbolic-ref --quiet --short HEAD 2>/dev/null && return
  local sha
  sha=$(git --no-optional-locks -C "$1" rev-parse --short HEAD 2>/dev/null) && echo "@$sha"
)

branch=""
if [ -n "$dir" ] && [ -d "$dir" ]; then
  cache_dir="${XDG_RUNTIME_DIR:-${TMPDIR:-/tmp}}/claude-statusline-$UID"
  cache="$cache_dir/${session//[^A-Za-z0-9_-]/_}"
  now=$(date +%s)
  c_time=0 c_dir="" c_branch=""
  cache_ok=
  if mkdir -pm 700 -- "$cache_dir" 2>/dev/null &&
      [[ -d "$cache_dir" && ! -L "$cache_dir" && -O "$cache_dir" &&
         $(stat -c %a -- "$cache_dir" 2>/dev/null) == 700 ]]; then
    cache_ok=1
  fi
  if [[ $cache_ok && -f "$cache" && ! -L "$cache" && -O "$cache" ]]; then
    { IFS= read -rd '' c_time; IFS= read -rd '' c_dir; IFS= read -rd '' c_branch; } <"$cache"
  fi
  case $c_time in ''|*[!0-9]*) c_time=0 ;; esac
  if [[ $c_dir == "$dir" && $c_time =~ ^[0-9]{1,10}$ ]] &&
      (( 10#$c_time <= now && now - 10#$c_time < GIT_CACHE_SECONDS )); then
    branch=$c_branch
  else
    branch=$(git_branch "$dir")
    if [[ $cache_ok ]] && temp=$(mktemp "$cache_dir/.branch.XXXXXX" 2>/dev/null); then
      printf '%s\0' "$now" "$dir" "$branch" >"$temp" && mv -fT -- "$temp" "$cache" 2>/dev/null ||
        rm -f -- "$temp"
    fi
  fi
fi

# --- permission mode: not in the documented input, so read the newest entry of
# the transcript. No badge when it is missing, "default" or "auto".
mode=""
if [ -f "$transcript" ]; then
  mode=$(tac "$transcript" 2>/dev/null |
    grep -m1 -o '^{"type":"permission-mode","permissionMode":"[A-Za-z]*"' | sed 's/.*:"//; s/"$//')
fi

# --- account: the config directory this session really uses. Its transcript lives
# there; CLAUDE_CONFIG_DIR covers the moment before one exists. The badge text and
# colours come from the account metadata.
# Any directory not listed there gets no badge.
profile=${CLAUDE_CONFIG_DIR:-}
if [[ -z "$profile" ]]; then
  case $transcript in
    */projects/*) profile=${transcript%%/projects/*} ;;
    *) profile=$HOME/.claude ;;
  esac
fi
acct="" acct_fg="" acct_bg=""
accounts_file="${MULTI_AGENT_ACCOUNTS_FILE:-$(dirname -- "${BASH_SOURCE[0]}")/accounts.example.json}"
if [ -f "$accounts_file" ]; then
  IFS=$'\t' read -r acct acct_fg acct_bg < <(jq -r --arg p "${profile%/}" --arg home "$HOME" '
    first(.accounts[]? | select(.provider == "claude")
      | select(((.home // "~/.claude") | sub("^~"; $home) | sub("^\\$HOME"; $home) | rtrimstr("/")) == $p)
      | [(.badge // .label // ""), (.accent // ""), (.badgeBackground // "")] | @tsv) // empty' "$accounts_file" 2>/dev/null)
fi

# --- width: Claude Code sets COLUMNS and needs four columns of spacing -------
cols=${COLUMNS:-0}
if [[ $cols =~ ^[0-9]{1,6}$ ]]; then cols=$((10#$cols)); else cols=0; fi
[ "$cols" -gt 0 ] || cols=80
max=$((cols - 4)); [ "$max" -ge 10 ] || max=10

# --- render -------------------------------------------------------------------
jq -r --arg mode "$mode" --arg acct "$acct" --arg acct_fg "$acct_fg" --arg acct_bg "$acct_bg" --arg branch "$branch" --arg home "$HOME" --argjson max "$max" '
# Labels are muted; values are bright.
{ mauve:"203;160;247", red:"240;122;156", peach:"245;158;110", yellow:"245;208;106",
  green:"148;224;143", teal:"134;223;208", sapphire:"116;199;236", blue:"122;167;247",
  text:"205;208;224", label:"139;141;163", rule:"85;87;110", track:"62;64;84",
  pill:"48;49;68", gold:"62;55;48",
  clay:"217;119;87" } as $base
# Account badge colours from "#RRGGBB"; the background defaults to the accent at
# 22% over the dark HUD base.
| def rgb: ltrimstr("#") | ascii_downcase | select(test("^[0-9a-f]{6}$"))
    | [.[0:2], .[2:4], .[4:6]] | map(explode | map(if . >= 97 then . - 87 else . - 48 end) | .[0] * 16 + .[1]);
  (($acct_fg | rgb) // [217,119,87]) as $fg
| (($acct_bg | rgb) // ([$fg, [30,31,46]] | transpose | map(.[0] * 0.22 + .[1] * 0.78 | round))) as $bg
| ($base + {acct:($fg | map(tostring) | join(";")), acct_bg:($bg | map(tostring) | join(";"))}) as $C
| 4 as $gap                # minimum space between the left and right side
| ($max >= 56) as $wide    # below this, everything is left-aligned
| def s($c; $t): {c:$c, t:$t};
  def pill($c; $t; $bg): [s($bg; "\ue0b6"), s($c; $t) + {bg:$bg}, s($bg; "\ue0b4")];
  def num: if type == "number" then . else null end;
  # Drop control and formatting characters, but keep ZWNJ, which Persian text needs.
  def clean: tostring | gsub("‌"; "") | gsub("[\\p{Cc}\\p{Cf}]"; "") | gsub(""; "‌");
  # Terminal columns, not characters.
  def wide_bmp: . == 8986 or . == 8987 or (. >= 9193 and . <= 9196) or . == 9200 or . == 9203
      or . == 9725 or . == 9726 or . == 9748 or . == 9749 or (. >= 9800 and . <= 9811) or . == 9855
      or . == 9875 or . == 9889 or . == 9898 or . == 9899 or . == 9917 or . == 9918 or . == 9924
      or . == 9925 or . == 9934 or . == 9940 or . == 9962 or . == 9970 or . == 9971 or . == 9973
      or . == 9978 or . == 9981 or . == 9989 or . == 9994 or . == 9995 or . == 10024 or . == 10060
      or . == 10062 or (. >= 10067 and . <= 10069) or . == 10071 or (. >= 10133 and . <= 10135)
      or . == 10160 or . == 10175 or . == 11035 or . == 11036 or . == 11088 or . == 11093;
  def width: if test("^[ -~]*$") then length else gsub("[\\p{Mn}\\p{Me}‌]"; "") | [explode[]
      | if . >= 127995 and . <= 127999 then 0
        elif (. >= 4352 and . <= 4447) or (. >= 11904 and . <= 42191) or (. >= 44032 and . <= 55203)
          or (. >= 63744 and . <= 64255) or (. >= 65040 and . <= 65135) or (. >= 65281 and . <= 65376)
          or (. >= 127744 and . <= 129791) or (. >= 131072 and . <= 262141) or wide_bmp then 2
        else 1 end] | add // 0 end;
  def trunc($n): if width <= $n then .
      else .[:$n * 2] | until(width < $n; .[:-1]) | sub("[ ‌]+$"; "") + "…" end;
  def level: if . >= 80 then "red" elif . >= 50 then "yellow" else "green" end;
  def bar($n): ([[(. * $n / 100 | round), 0] | max, $n] | min) as $f
      | [s(level; "\ud83e\udf0b" * $f // ""), s("track"; "\ud83e\udf0b" * ($n - $f) // "")];
  def dur: floor | if . >= 86400 then "\(. / 86400 | floor)d\(. % 86400 / 3600 | floor)h"
      elif . >= 3600 then "\(. / 3600 | floor)h\(. % 3600 / 60 | floor)m"
      elif . >= 60 then "\(. / 60 | floor)m" else "<1m" end;
  def tok: if . >= 1000000 then "\(. / 100000 | floor / 10)M"
      elif . >= 1000 then "\(. / 1000 | floor)K" else "\(floor)" end;
  def money: (. * 100 | round) as $c | "\($c / 100 | floor).\($c % 100 | tostring | if length < 2 then "0" + . else . end)";

  # A row is a list of {k, side, v}: v lists variants from widest to narrowest. Each step
  # moves one segment to variant i, or removes it (i = null), until the row fits.
  # .sep is drawn before a segment unless it is the first one on its side.
  def spans: map({x:.v[.i // 0], sep:(.sep // "  ")}) | map(select(.x | length > 0))
      | reduce .[] as $e ([]; if length > 0 then . + [s("rule"; $e.sep)] + $e.x else $e.x end);
  def cells: map(.t) | add // "" | width;
  def left: map(select(.side == "l")) | spans;
  def right: map(select(.side == "r")) | spans;
  def fits: if $wide and (left | length > 0) and (right | length > 0)
      then (left | cells) + $gap + (right | cells) <= $max
      else (spans | cells) <= $max end;
  def paint: map(select(.t != "") | "\u001b[\(if .b then "1;" else "" end)\(if .bg then "48;2;\($C[.bg]);" else "" end)38;2;\($C[.c])m\(.t)\u001b[0m") | add // "";
  def render($steps):
      map(select(.v != null))
      | reduce $steps[] as [$k, $i] (.;
          if fits then . elif $i == null then map(select(.k != $k))
          else map(if .k == $k then .i = ([$i, (.v | length) - 1] | min) else . end) end)
      | if length == 0 then empty
        elif $wide and (left | length > 0) and (right | length > 0)
          then (left | paint) + " " * ($max - (left | cells) - (right | cells)) + (right | paint)
        else spans | paint end;

  . as $in | now as $now

  # ---- row 1: identity ----
  | ((.model.display_name // .model.id) | if . then clean else null end) as $model
  | (($model // "") | sub(" *\\(.*\\)$"; "")) as $short
  | (($model // "")[($short | length):]) as $suffix
  | (.effort.level // null) as $effort
  | (if $effort then [s("rule"; " | "), s("peach"; $effort | clean | (.[:1] | ascii_upcase) + .[1:])] else [] end) as $eff
  | (.workspace.current_dir // .cwd // "") as $cwd
  | (.workspace.project_dir // $cwd) as $pdir
  | ((.worktree.name // .workspace.git_worktree // "") | clean) as $wt
  | ($cwd | split("/") | last // "") as $base
  | ((if $cwd == "" then "" elif $cwd == $home then "~"
      elif $pdir != $home and $pdir != "" and ($cwd | startswith($pdir + "/")) then
        ($pdir | split("/") | last) + (if ($cwd[($pdir | length) + 1:] | contains("/")) then "/…/" else "/" end) + $base
      elif $base == $wt and $wt != "" then (.workspace.repo.name // $base)
      elif $base == "" then "/" else $base end) | clean) as $where
  | ((if $cwd == $home or ($cwd | startswith($home + "/")) then "~" + $cwd[($home | length):] else $cwd end) | clean) as $tilde
  | ({plan:"PLAN", acceptEdits:"EDITS", bypassPermissions:"BYPASS"}[$mode]) as $badge
  | ($branch | clean) as $br
  | ([ {k:"model", side:"l", v:(if $model then
          [ [s("mauve"; "◆ "), s("mauve"; $short) + {b:true}, s("label"; $suffix)] + $eff,
            [s("mauve"; $short) + {b:true}] + $eff,
            [s("mauve"; $short | trunc([$max - ($eff | cells), 4] | max)) + {b:true}] + $eff ]
          elif $effort then [[s("peach"; $effort | clean)]] else null end)},
       {k:"fast", side:"l", v:(if .fast_mode == true then [[s("yellow"; "fast")]] else null end)},
       {k:"acct", side:"l", v:(if $acct != "" then [pill("acct"; $acct | clean | trunc(12); "acct_bg")] else null end)},
       {k:"mode", side:"l", v:(if $badge then [pill("yellow"; $badge; "gold")] else null end)},
       {k:"dir", side:"r", v:(if $where != "" then
          [(if ($tilde | width) <= 44 then $tilde else $where | trunc(32) end), ($where | trunc(32)), ($where | trunc(16))]
          | map([s("blue"; "\uf413  "), s("blue"; .)]) else null end)},
       {k:"branch", side:"r", sep:" | ", v:(if $br != "" then [36, 24, 16] | map(. as $n | [s("mauve"; "\uf418  "), s("mauve"; $br | trunc($n))]) else null end)},
       {k:"wt", side:"r", v:(if $wt != "" then [24, 12] | map(. as $n | pill("text"; "WT: " + ($wt | trunc($n)); "pill")) else null end)}
     ] | render([["dir",1],["branch",1],["wt",1],["model",1],["branch",2],["dir",2],["wt",null],
                 ["dir",null],["branch",null],["mode",null],["fast",null],["model",2],["acct",null]])),

  # ---- row 2: context and limits ----
  # used_percentage is relative to the auto-compact window (or to full capacity when
  # auto-compact is off), so full-capacity usage is computed separately.
  ( ($in.context_window // {}) as $cw
  | ($cw.used_percentage | num) as $used
  | ($cw.total_input_tokens | num) as $tok | ($cw.context_window_size | num) as $size
  | (if $used != null and ($tok // 0) > 0 and ($size // 0) > 0 then $tok * 100 / $size else null end) as $full
  # Room left before auto-compact. There is no threshold field, so the window is
  # derived from used_percentage (a whole number): accurate to about 1% of it.
  # Hidden early on (too imprecise) and when the window equals the full context,
  # which means auto-compact is off.
  | (if $used != null and $used >= 3 and $used < 100 and ($tok // 0) > 0 then $tok * 100 / $used else null end) as $win
  | (if $win != null and ($size // 0) > 0 and ($win - $size | fabs) <= $size * 0.02 then null else $win end) as $acw
  | (if $acw == null then null else ([$acw - $tok, 0] | max) end) as $left
  | def limit($label; $x):
        ($x.used_percentage | num) as $p | ($x.resets_at | num) as $r
        | if $p == null or ($r != null and $r <= $now) then null
          else [s("label"; $label + " "), s($p | floor | level; "\($p | floor)%")] as $b
            | [ $b + (if $r then [s("label"; " ↻ " + ($r - $now | dur))] else [] end), $b ] end;
    (if $used == null then null else
        [s("label"; "CTX ")] as $l
        | [s($used | floor | level; "\($used | floor)%")] as $p
        | ([14, 10, 6] | map(. as $n | $l + ($used | bar($n)) + [s("label"; " ")] + $p)) + [$l + $p] end) as $main
  | [ {k:"ctx", side:"l", v:$main},
      # Tokens over the window they count against: the auto-compact window when one is
      # active (rounded, since it is derived), otherwise the full model context.
      {k:"full", side:"l", sep:" · ", v:(if $full == null then null
          elif $acw != null then [[s("text"; "\($tok | tok)/\($acw / 10000 | round * 10000 | tok)")]]
          elif $win != null then [[s("text"; "\($tok | tok)/\($size | tok)")]]
          else [[s("text"; "\($tok | tok)")]] end)},
      {k:"auto", side:"l", sep:"  ", v:(if $left == null then null else
          ($used | floor | level) as $lv
          | (if $used >= 90 then "red" else $lv end) as $c
          | [ pill($c; " " + ($left | tok) + " to compact"; "pill"),
              pill($c; " " + ($left | tok); "pill") ] end)},
      {k:"h5", side:"r", v:limit("5H"; $in.rate_limits.five_hour // {})},
      {k:"d7", side:"r", sep:" | ", v:limit("7D"; $in.rate_limits.seven_day // {})}
    ] | render([["ctx",1],["auto",1],["ctx",2],["d7",1],["h5",1],["full",null],["ctx",3],["d7",null],["h5",null],["auto",null]]) ),

  # ---- row 3: efficiency (dropped in very narrow panes) ----
  ( if $max < 36 then empty else
    ($in.prompt_cache // {}) as $pc
  | ($pc.expires_at | num) as $exp
  | ($pc.caching_observed == true) as $seen
  | ($pc.hit_ratio | num) as $hit
  | ($in.cost.total_duration_ms | num) as $ms | ($in.cost.total_cost_usd | num) as $usd
  | [ {k:"hit", side:"l", v:(if $seen and $hit != null then
          [[s("label"; "Cache "), s("teal"; "\($hit * 100 | floor)%")]] else null end)},
      {k:"state", side:"l", sep:" · ", v:(if ($seen | not) or ($pc.warm | type) != "boolean" then null
          elif $pc.warm and ($exp == null or $exp > $now) then
            (if $exp then [[s("peach"; "● Warm"), s("label"; "  " + ($exp - $now | dur) + " left")]] else [] end) + [[s("peach"; "● Warm")]]
          else [[s("sapphire"; "○ Cold")]] end)},
      {k:"time", side:"r", v:(if ($ms // 0) > 0 then ($ms / 1000 | dur) as $d
          | [[s("label"; "\uf43a  "), s("text"; $d)]] else null end)},
      {k:"cost", side:"r", sep:" · ", v:(if ($usd // 0) > 0 then [[s("text"; "≈$\($usd | money)")]] else null end)}
    ] | render([["state",1],["time",null],["hit",null],["cost",null]]) end )
' <<<"$input" 2>/dev/null
exit 0
