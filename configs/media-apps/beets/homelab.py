"""House rules for the music library on dune (beets plugin "homelab").

Commands, run by run.sh in this order after `beet import`:

  beet homelab-prep     keep the original genres, fix album artists and
                        artist spellings, clean album and track titles,
                        name loose singles
  beet ftintitle        (beets) move "feat. X" from the artist to the title
  beet homelab-genre    album-artist aliases, then genres from MusicBrainz
                        mapped to the house list, then the artist and album
                        genre rules (rules.yaml)
  beet homelab-report   CSV files comparing the files with the database

Everything changes the beets database only. Files are written later by
`beet write`, in the write job.
"""

import collections
import csv
import os
import re
import time
import unicodedata

import requests
import yaml
from beets import plugins, ui
from beets.plugins import BeetsPlugin
from beets.util import extension
from mediafile import MediaFile
from unidecode import unidecode

# ftintitle splits the artist at "feat.", "ft." and "featuring", but also at
# "&", "and", "with", "vs" and "con", which breaks duos and band credits
# ("Eric B. & Rakim" -> "Eric B." with "(feat. Eric B.)" in the title,
# "Marvin Gaye with Tammi Terrell"). Only real guest credits move.
_feat_tokens = plugins.feat_tokens
plugins.feat_tokens = lambda for_artist=True, custom_words=None: _feat_tokens(False, custom_words)

# beets gives files without an extension one, by asking ffprobe for the
# format and then copying the file next to itself with the extension added.
# That would write into the music shares during the import (and crash the
# dry run, where they are read-only and ffprobe is missing). Files without
# an extension stay as they are; beets skips them as unreadable.
extension.fix_extension = lambda path, logger=None: path

MB_API = "https://musicbrainz.org/ws/2/"
# Joint credits: "A & B", "A and B", "A, B", "A with B", "A x B", "A vs. B".
COLLAB = re.compile(r"\s+(?:&|and|with|x|vs\.?|feat\.?|ft\.?)\s+|,\s*|\s+/\s+", re.IGNORECASE)
# Several album artists in one field: "A; B" or "A / B / Label".
SEP = re.compile(r";|\s/\s")
MB_AGENT = "beets/2.14.1 ( https://beets.io/ )"
AFRO = {"Afrobeat", "Afrobeats", "World"}
FEAT = re.compile(r"\s+(?:feat\.?|ft\.?|featuring)\s+.*$", re.IGNORECASE)
# Download-site names and rip details in titles, in brackets or after "|".
JUNK = re.compile(
    r"\s*(?:[\[(][^\])]*(?:\.com|\.net|\.ng|www\.|@|kbps|\bmp3\b|\bflac\b|"
    r"\bexplicit\b|pmedia|\[album\])[^\])]*[\])]"
    r"|\s[-|/]+\s*\S*(?:\.com|\.net|\.ng)\S*)",
    re.IGNORECASE,
)
SITE_PREFIX = re.compile(r"^_?[A-Za-z0-9]+_(?:net|com|ng)_+", re.IGNORECASE)
PUNCT = str.maketrans({"‐": "-", "‑": "-", "‒": "-",
                       "–": "-", "−": "-", "‘": "'",
                       "’": "'", "“": '"', "”": '"'})


def key(name):
    """Loose identity of a name: case, accents, punctuation, '&'/'and' and a
    leading 'The' do not matter."""
    s = unidecode(unicodedata.normalize("NFKC", name or "")).lower()
    s = re.sub(r"^the\s+", "", s.replace("&", " and "))
    return re.sub(r"[^a-z0-9]", "", s)


def clean(text):
    """Remove download-site junk and use plain hyphens and apostrophes."""
    text = (text or "").translate(PUNCT)
    text = SITE_PREFIX.sub("", text)
    return re.sub(r"\s{2,}", " ", JUNK.sub("", text)).strip(" -_|")


# Album names that are only a download site or a slogan: no real album.
SITE_ONLY = re.compile(
    r"\S*(?:\.com|\.net|\.ng)\S*|@\S+|.*\b(?:follow us|twitter|facebook)\b.*|naija ?jamz",
    re.IGNORECASE,
)


def clean_album(text):
    text = clean(text)
    return "" if SITE_ONLY.fullmatch(text) else text


def is_matched(obj):
    """Tags applied from MusicBrainz in this import (not just an old ID)."""
    return obj.get("data_source") == "MusicBrainz"


def path_str(item):
    return os.fsdecode(item.path)


def clean_item(it):
    """Download junk out of title, album and artists (before matching)."""
    it.title = clean(it.title) or it.title
    it.album = clean_album(it.album)
    if it.artist:
        it.artist = clean(it.artist) or it.artist
    if it.albumartist:
        it.albumartist = clean(it.albumartist) or it.albumartist


class MBUnavailable(Exception):
    """MusicBrainz stayed busy or unreachable for one request."""


class HomelabPlugin(BeetsPlugin):
    def __init__(self):
        super().__init__()
        self.config.add({"rules": "/beets/config/rules.yaml"})
        self._rules = None
        self._imported = None
        self.register_listener("import_task_created", self.before_matching)
        self.register_listener("import_task_choice", self.remember_distance)

    def remember_distance(self, session, task):
        """Keep the match distance for the report."""
        match = getattr(task, "match", None)
        if match is not None and getattr(task, "items", None):
            for it in task.items:
                it["hl_match_distance"] = round(float(match.distance), 3)

    def before_matching(self, task, session):
        """Clean download junk from the tags before MusicBrainz matching, so
        "Ginger (320kbps)" is compared as "Ginger". Albums that are not
        matched keep the cleaned values too.

        Folders whose files are all in the database already are dropped, so
        a restarted dry run goes on where it stopped. (beets' own
        `incremental` records grouped albums by file but checks by folder,
        so with `group_albums` it never skips anything.)"""
        items = getattr(task, "items", None) or []
        if self._imported is None:
            self._imported = {it.path for it in session.lib.items()}
        if items and all(it.path in self._imported for it in items):
            return []
        for it in items:
            clean_item(it)
        return [task]

    @property
    def rules(self):
        if self._rules is None:
            with open(self.config["rules"].as_filename(), encoding="utf-8") as f:
                r = yaml.safe_load(f)
            self._rules = {
                "artist_genre": {key(n): g for g, names in r["artist_genres"].items() for n in names},
                "album_genre": [(re.compile(p), g) for g, ps in r["album_genres"].items() for p in ps],
                "albumartist": {key(n): c for c, names in r["albumartist_aliases"].items() for n in names},
                "artist": {key(n): c for c, names in r["artist_aliases"].items() for n in names},
                "placeholder": {key(n) for n in r["placeholder_artists"]},
                "va": {key(n) for n in r["various_artists"]} | {key("Various Artists")},
                "keep": [re.compile(p) for p in r.get("keep_file_tags") or []],
            }
        return self._rules

    def commands(self):
        cmds = []
        for name, func, helptext in (
            ("homelab-reset", self.reset, "re-read unmatched albums from their files"),
            ("homelab-prep", self.prep, "album artists, spellings, titles, singles"),
            ("homelab-genre", self.genre, "apply the house genre rules"),
            ("homelab-report", self.report, "write CSV reports: homelab-report DIR"),
        ):
            c = ui.Subcommand(name, help=helptext)
            c.func = func
            cmds.append(c)
        return cmds

    # --------------------------------------------------------------- reset

    def reset(self, lib, opts, args):
        """Start the house rules again from the files: albums MusicBrainz did
        not match are read again from their files and cleaned as on import,
        so a changed rule applies to the original tags, not to the result of
        the last run. Matched albums are refreshed by `beet mbsync`. Folders
        in keep_file_tags (wrong matches) lose their match and keep the
        files' tags."""
        keep = self.rules["keep"]
        n_read = n_unmatched = n_gone = 0
        # Files moved or deleted outside beets leave the database.
        for it in list(lib.items()):
            if not os.path.exists(it.path):
                it.remove(delete=False, with_album=True)
                n_gone += 1
        for album in lib.albums():
            album_items = list(album.items())
            if not album_items:
                continue
            folder = os.path.dirname(path_str(album_items[0]))
            wrong = any(p.search(folder) for p in keep)
            if is_matched(album) and not wrong:
                continue
            for it in album_items:
                it.read()
                clean_item(it)
                if wrong:
                    it["data_source"] = ""
                it.store()
                n_read += 1
            first = album_items[0]
            for k in ("album", "albumartist", "albumartists", "year", "albumtype",
                      "comp", "mb_albumid", "mb_releasegroupid", "mb_albumartistid"):
                if k in first:
                    album[k] = first[k]
            if wrong:
                n_unmatched += 1
                album["data_source"] = ""
                for k in ("hl_mb_rg_tags", "hl_mb_artist_tags", "hl_match_distance"):
                    if k in album:
                        del album[k]
            album.store()
        ui.print_(f"homelab-reset: {n_gone} missing files removed from the database, "
                  f"{n_read} tracks read from their files, "
                  f"{n_unmatched} wrongly matched albums unmatched")

    # ---------------------------------------------------------------- prep

    def prep(self, lib, opts, args):
        r = self.rules
        items = list(lib.items())

        # Keep the genres the files came with, once, for the report and as a
        # fallback when Last.fm knows nothing.
        for it in items:
            if "orig_genre" not in it:
                it["orig_genre"] = "; ".join(it.genres or [])
                it.store()

        # 1. Spelling of every artist name: plain punctuation, aliases, then
        #    one spelling per loose identity. A spelling MusicBrainz uses wins,
        #    otherwise the most common one.
        votes = collections.defaultdict(collections.Counter)
        for it in items:
            for field in ("artist", "albumartist"):
                name = (it[field] or "").translate(PUNCT).strip()
                if name:
                    weight = 1000 if is_matched(it) else 1
                    votes[key(name)][name] += weight
        canonical = {}
        for k, counter in votes.items():
            best = max(counter.items(), key=lambda kv: (kv[1], not kv[0].isupper(), not kv[0].islower()))
            canonical[k] = best[0]

        def spell(name):
            name = (name or "").translate(PUNCT).strip()
            if not name:
                return name
            alias = r["artist"].get(key(name))
            return alias or canonical.get(key(name), name)

        for album in lib.albums():
            album_items = list(album.items())
            matched = is_matched(album)

            # 2. Track artists and titles.
            for it in album_items:
                new_artist = spell(it.artist)
                if key(it.artist) in r["placeholder"]:
                    new_artist = it.artist  # reported, not guessed
                if new_artist != it.artist:
                    it.artist = new_artist
                    if not matched:
                        it.artists = [new_artist]
                if not matched:
                    it.title = clean(it.title) or it.title
                # Plain hyphens and apostrophes everywhere, also in
                # MusicBrainz titles ("Can’t" -> "Can't"), so search works.
                it.title = (it.title or "").translate(PUNCT)
                it.store()

            # 3. Album artist: no "feat.", one name, Various Artists spelled
            #    one way, aliases for band credits.
            aa = FEAT.sub("", (album.albumartist or "").translate(PUNCT)).strip()
            aa = SEP.split(aa)[0].strip()
            if not aa or key(aa) in r["placeholder"] or SITE_ONLY.fullmatch(aa):
                names = collections.Counter(
                    FEAT.sub("", it.artist).strip() for it in album_items if it.artist
                )
                top, n = names.most_common(1)[0] if names else ("", 0)
                top = SEP.split(top)[0].strip()
                ok = n >= 0.6 * len(album_items) and key(top) not in r["placeholder"] and not SITE_ONLY.fullmatch(top)
                aa = top if ok else "Various Artists"
            if key(aa) in r["va"]:
                aa = "Various Artists"
            aa = spell(aa)
            if aa != album.albumartist:
                album.albumartist = aa
                album.albumartists = [aa]
                if aa == "Various Artists":
                    album.comp = True

            if album.album and album.album.translate(PUNCT) != album.album:
                album.album = album.album.translate(PUNCT)

            # 4. Album title junk (unrecognised albums only).
            if not matched:
                title = clean_album(album.album)
                if title != album.album:
                    album.album = title
            album.store(inherit=True)

            # 5. Loose singles: no album name -> the song's own title.
            if not matched and not (album.album or "").strip():
                for it in album_items:
                    it.load()
                    it.album = it.title
                    it.albumtype = "single"
                    it.store()

    # --------------------------------------------------------------- genre

    def _rule(self, *names, paths=()):
        r = self.rules
        for n in names:
            n = FEAT.sub("", n or "")
            # The full credit first ("Tony Allen & Hugh Masekela" -> Jazz),
            # then its first artist ("Ali Farka Touré with Ry Cooder" ->
            # Ali Farka Touré -> World).
            g = r["artist_genre"].get(key(n)) or r["artist_genre"].get(
                key(COLLAB.split(n, maxsplit=1)[0]))
            if g:
                return g
        for text in paths:
            for pattern, g in r["album_genre"]:
                if pattern.search(text or ""):
                    return g
        return None

    @staticmethod
    def _combine(rule, found):
        if rule in AFRO:
            rest = [g for g in found if g not in AFRO]
        else:
            rest = [g for g in found if g != rule]
        return ([rule] + rest)[:2] if rule else found[:2]

    # MusicBrainz genres. Last.fm, which beets' lastgenre plugin uses, needs a
    # paid key for tag lookups since 2026, so the genres come from the
    # community-voted MusicBrainz genres and tags instead: the album's release
    # group first, then the artist. Answers are kept in the database
    # (hl_mb_rg_tags, hl_mb_artist_tags) so a second run asks again only for
    # what is new. MusicBrainz allows one request per second.

    _last_request = 0.0
    _artist_cache = None

    def _mb(self, path, **params):
        """One MusicBrainz request. Busy answers (503) and network errors are
        retried; when MusicBrainz stays unavailable, MBUnavailable is raised
        so that nothing is recorded and the next run asks again."""
        params["fmt"] = "json"
        for attempt in range(8):
            wait = self._last_request + 1.1 - time.time()
            if wait > 0:
                time.sleep(wait)
            self._last_request = time.time()
            try:
                r = requests.get(MB_API + path, params=params, timeout=30,
                                 headers={"User-Agent": MB_AGENT})
            except requests.RequestException as e:
                self._log.debug("musicbrainz {}: {}", path, e)
                time.sleep(5)
                continue
            if r.status_code == 200:
                return r.json()
            if r.status_code in (400, 404):
                return {}
            try:
                after = float(r.headers.get("Retry-After", ""))
            except ValueError:
                after = 0
            time.sleep(min(max(after, 2 * (attempt + 1)), 30))
        raise MBUnavailable(path)

    @staticmethod
    def _votes(obj):
        """MusicBrainz genres and tags, most votes first."""
        votes = collections.Counter()
        for entry in (obj.get("genres") or []) + (obj.get("tags") or []):
            votes[entry["name"]] = max(votes[entry["name"]], entry.get("count", 0))
        return [name for name, n in votes.most_common() if n > 0]

    def _artist_tags(self, name, mbid=""):
        if self._artist_cache is None:
            self._artist_cache = {}
        k = mbid or key(name)
        if not k or key(name) in self.rules["placeholder"] or name == "Various Artists":
            return []
        if k not in self._artist_cache:
            obj = self._mb(f"artist/{mbid}", inc="genres+tags") if mbid else {}
            if not obj and name:
                # Search results carry the artist's tags (genres are tags
                # too), so no second request is needed.
                found = self._mb("artist", query=f'artist:"{name}"', limit=3).get("artists", [])
                best = [a for a in found if key(a.get("name")) == key(name) and a.get("score", 0) >= 90]
                if best:
                    obj = best[0]
            votes = self._votes(obj or {})
            # A joint credit ("Hans Zimmer and John Powell", "Carbon Based
            # Lifeforms & Solar Fields") is no artist of its own: then the
            # first name in it.
            if not votes and name and not mbid:
                first = COLLAB.split(name, maxsplit=1)[0].strip()
                if first and key(first) != key(name):
                    votes = self._artist_tags(first)
            self._artist_cache[k] = votes
        return self._artist_cache[k]

    def genre(self, lib, opts, args):
        lastgenre = next(p for p in plugins.find_plugins() if p.name == "lastgenre")

        def house(names):
            """Map any genre names onto the house list (aliases + whitelist
            from the lastgenre config), keeping their order."""
            parts = [p.strip() for n in names for p in re.split(r"[;,/]|\s-\s", n or "") if p.strip()]
            out = []
            for p in parts:
                for g in lastgenre._resolve_genres([p]):
                    g = g.title()
                    if g not in out:
                        out.append(g)
            return out

        albums = list(lib.albums())

        # Lookups that came back empty in an earlier run may have hit a busy
        # MusicBrainz (before failures were kept apart): ask again once.
        # Version 2: again after joint credits learned to fall back to the
        # first artist; track lookups on Various Artists albums too.
        if not lib.albums("hl_mb_retried:2"):
            for album in albums:
                for k in ("hl_mb_rg_tags", "hl_mb_artist_tags"):
                    if k in album and not album[k]:
                        del album[k]
                album["hl_mb_retried"] = 2
                album.store()
            for it in lib.items():
                if it._values_flex.get("hl_mb_track_artist_tags") == "":
                    del it["hl_mb_track_artist_tags"]
                    it.store()
        unavailable = 0

        # Album-artist aliases ("Femi Anikulapo Kuti and the Positive Force"
        # -> "Femi Kuti"). Done here, after ftintitle, which would otherwise
        # read "and the Positive Force" as a guest and move it to the title.
        for album in albums:
            aa = self.rules["albumartist"].get(key(album.albumartist), album.albumartist)
            if aa != album.albumartist:
                album.albumartist = aa
                album.albumartists = [aa]
                album.store(inherit=True)
        # Track-artist aliases again: ftintitle has just turned
        # "Young Jeezy feat. Akon" into "Young Jeezy".
        for it in lib.items():
            ar = self.rules["artist"].get(key(it.artist))
            if ar and ar != it.artist:
                it.artist = ar
                it.artists = [ar]
                it.store()

        for n, album in enumerate(albums, 1):
            if n % 50 == 0:
                ui.print_(f"homelab-genre: {n}/{len(albums)} albums")
            try:
                self._album_genre(album, house)
            except MBUnavailable as e:
                unavailable += 1
                self._log.warning("musicbrainz unavailable ({}); {} left for the next run",
                                  e, album.album)
        if unavailable:
            ui.print_(f"homelab-genre: {unavailable} albums left without genres "
                      "(MusicBrainz unavailable); run the dry run again")

    def _album_genre(self, album, house):
        """Genres for one album (and, on Various Artists albums, its tracks).
        Raises MBUnavailable before storing anything when MusicBrainz is
        unavailable."""
        album_items = list(album.items())

        # 1. The album (release group), when known.
        if "hl_mb_rg_tags" not in album:
            rg = album.get("mb_releasegroupid") or ""
            album["hl_mb_rg_tags"] = "; ".join(
                self._votes(self._mb(f"release-group/{rg}", inc="genres+tags"))) if rg else ""
        found = house(album["hl_mb_rg_tags"].split("; "))
        source = "album" if found else ""

        # 2. The artist.
        if not found and album.albumartist != "Various Artists":
            if "hl_mb_artist_tags" not in album:
                album["hl_mb_artist_tags"] = "; ".join(
                    self._artist_tags(album.albumartist, album.get("mb_albumartistid") or ""))
            found = house(album["hl_mb_artist_tags"].split("; "))
            source = "artist" if found else ""

        # 3. The genres the files came with.
        if not found:
            orig = collections.Counter(g for it in album_items for g in house([it.get("orig_genre", "")]))
            found = [g for g, _ in orig.most_common(2)]
            source = "old tags" if found else "none"

        paths = [album.album] + [path_str(it) for it in album_items[:1]]
        rule = self._rule(album.albumartist, paths=paths)
        album.genres = self._combine(rule, found)
        album["hl_genre_source"] = ("rule + " if rule else "") + source
        album.store(inherit=True)

        # Various Artists: genre per track, from the track artist.
        if album.albumartist == "Various Artists":
            for it in album_items:
                it.load()
                # Own key: album fields such as hl_mb_artist_tags are
                # copied onto the album's tracks.
                if "hl_mb_track_artist_tags" not in it:
                    it["hl_mb_track_artist_tags"] = "; ".join(self._artist_tags(
                        FEAT.sub("", it.artist or "").split(";")[0].strip(),
                        it.get("mb_artistid") or ""))
                    it.store()
                own = house(it["hl_mb_track_artist_tags"].split("; "))
                # Then the track's own old genre, then the album's.
                own = own or house([it.get("orig_genre", "")])
                rule = self._rule(it.artist, paths=[it.album, path_str(it)])
                genres = self._combine(rule, own or list(album.genres or []))
                if genres != list(it.genres or []):
                    it.genres = genres
                    it.store()

    # -------------------------------------------------------------- report

    def report(self, lib, opts, args):
        out = args[0] if args else "/data/report"
        os.makedirs(out, exist_ok=True)
        fields = ("artist", "albumartist", "album", "title", "genres", "year", "track")
        changes = open(os.path.join(out, "changes.csv"), "w", newline="", encoding="utf-8")
        cw = csv.writer(changes)
        cw.writerow(["path", "matched", "field", "file", "new"])
        merges = collections.Counter()
        genre_moves = collections.Counter()
        albums = open(os.path.join(out, "albums.csv"), "w", newline="", encoding="utf-8")
        aw = csv.writer(albums)
        aw.writerow(["folder", "matched", "distance", "albumartist", "album", "year", "genres",
                     "genre source", "original genres"])
        totals = collections.Counter()

        for album in lib.albums():
            album_items = list(album.items())
            matched = "yes" if is_matched(album) else "no"
            totals["albums"] += 1
            totals["albums matched"] += is_matched(album)
            orig = collections.Counter(it.get("orig_genre", "") for it in album_items).most_common(1)
            dist = album_items[0].get("hl_match_distance", "") if album_items and is_matched(album) else ""
            aw.writerow([os.path.dirname(path_str(album_items[0])) if album_items else "", matched, dist,
                         album.albumartist, album.album, album.year, "; ".join(album.genres or []),
                         album.get("hl_genre_source", ""), orig[0][0] if orig else ""])
            for it in album_items:
                totals["tracks"] += 1
                try:
                    mf = MediaFile(it.path)
                except Exception as e:  # unreadable file: report and go on
                    cw.writerow([path_str(it), matched, "ERROR", repr(e), ""])
                    continue
                changed = False
                for f in fields:
                    old = getattr(mf, f)
                    new = it[f]
                    if f == "genres":
                        old, new = "; ".join(old or []), "; ".join(new or [])
                    if (old or "") != (new or "") and not (f in ("year", "track") and not new):
                        cw.writerow([path_str(it), matched, f, old, new])
                        changed = True
                        if f in ("artist", "albumartist") and old:
                            merges[(f, old, new)] += 1
                        if f == "genres":
                            genre_moves[(old, new)] += 1
                totals["tracks changed"] += changed

        changes.close()
        albums.close()
        with open(os.path.join(out, "artist-names.csv"), "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(["field", "file", "new", "tracks"])
            for (field, old, new), n in merges.most_common():
                w.writerow([field, old, new, n])
        with open(os.path.join(out, "genres.csv"), "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(["file", "new", "tracks"])
            for (old, new), n in genre_moves.most_common():
                w.writerow([old, new, n])
        with open(os.path.join(out, "summary.txt"), "w", encoding="utf-8") as f:
            for k, v in totals.items():
                f.write(f"{k}: {v}\n")
        ui.print_(f"report written to {out}: " + ", ".join(f"{k} {v}" for k, v in totals.items()))
