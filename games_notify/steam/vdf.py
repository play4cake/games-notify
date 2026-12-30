"""EN: Parser for text VDF (KeyValues) from the output of `steamcmd +app_info_print <appid>`.

  steamcmd output is noise lines mixed with blocks like:
      "730"
      {
          "common" { "name" "Counter-Strike 2" ... }
          "depots" { "branches" { "public" { "buildid" "123" "timeupdated" "1766..." } } }
      }
RU: Разбор текстового VDF (KeyValues) из вывода `steamcmd +app_info_print <appid>`.

  Вывод steamcmd - посторонние строки вперемешку с блоками вида:
      "730"
      {
          "common" { "name" "Counter-Strike 2" ... }
          "depots" { "branches" { "public" { "buildid" "123" "timeupdated" "1766..." } } }
      }
"""

import re

_TOKEN = re.compile(r'"((?:[^"\\]|\\.)*)"|([{}])')


def _unescape(s):
    return s.replace('\\"', '"').replace("\\\\", "\\")


def parse_object(text, brace_pos):
    """EN: Parse the object starting with '{' at brace_pos. Returns a dict.
    RU: Разобрать объект, начинающийся с '{' в позиции brace_pos. Возвращает dict.
    """
    root = {}
    stack = [root]
    key = None
    for m in _TOKEN.finditer(text, brace_pos + 1):
        s, br = m.group(1), m.group(2)
        if br == "{":
            new = {}
            stack[-1][key if key is not None else ""] = new
            stack.append(new)
            key = None
        elif br == "}":
            stack.pop()
            key = None
            if not stack:
                return root
        elif key is None:
            key = _unescape(s)
        else:
            stack[-1][key] = _unescape(s)
            key = None
    return root  # truncated output: return what was parsed · оборванный вывод: возвращаем то, что разобрали


def app_blocks(text, appids):
    """EN: -> {appid: dict} for the appids whose block was found in the output (the last one if repeated).
    RU: -> {appid: dict} для тех appid, чей блок нашёлся в выводе (последний, если повторяется).
    """
    out = {}
    for appid in appids:
        found = None
        for m in re.finditer(r'^"%d"\s*\n\s*\{' % appid, text, re.M):
            found = m
        if found:
            out[appid] = parse_object(text, text.index("{", found.start()))
    return out


def branches(block, wanted):
    """EN: -> {branch: {"buildid": str, "timeupdated": int}} for branches from wanted that have no password.
    RU: -> {ветка: {"buildid": str, "timeupdated": int}} для веток из wanted, у которых нет пароля.
    """
    br = (block.get("depots") or {}).get("branches") or {}
    out = {}
    for name in wanted:
        b = br.get(name)
        if not isinstance(b, dict) or b.get("pwdrequired") == "1" or not b.get("buildid"):
            continue
        try:
            ts = int(b.get("timeupdated") or 0)
        except ValueError:
            ts = 0
        out[name] = {"buildid": b["buildid"], "timeupdated": ts}
    return out
