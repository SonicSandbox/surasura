//! Generate's walk, the part that is bytes and numbers: a batch of the token store's rows unpacked, their name joins
//! made and laid one file after another as `app/walk_core.py`'s `Core._batch` lays them. It decides nothing a learner
//! sees that the Python doesn't decide the same way; a row it can't read is left to the Python (`read` says so).
//!
//! A plain C interface, called through ctypes. What it hands out lives in the `Walk` until its next `read`.
mod names;

use libdeflater::{Crc, DecompressionError, Decompressor};
use names::Joins;
use std::collections::HashMap;
use std::panic::{catch_unwind, AssertUnwindSafe};
use std::slice::from_raw_parts;

const WORDS_RULE: u16 = 1; // sentence_table.WORDS_RULE
const UNCOUNTED: u16 = 0xFFFF; // sentence_table._UNCOUNTED
const LARGEST: usize = 1 << 30;

pub struct Walk {
    joins: Joins,
    unpack: Decompressor,
    room: Vec<u8>,
    told: usize,
    made: String,
    base: Vec<i64>,
    starts: Vec<i64>,
    file_of: Vec<i64>,
    ids: Vec<i32>,
    raw: Vec<u8>,
    text_at: Vec<i64>,
    codes: Vec<u16>,
    totals: Vec<i64>,
    kept: Vec<u8>,
    place: Vec<u32>,
    types: HashMap<i32, (u8, String)>,
}

/// The batch, as pointers into the `Walk`. An id below 0 is a join's token: -1 - its number in the order made.
#[repr(C)]
pub struct Batch {
    sentences: i64,
    tokens: i64,
    bytes: i64,
    made_bytes: i64,
    base: *const i64,
    starts: *const i64,
    file_of: *const i64,
    ids: *const i32,
    raw: *const u8,
    text_at: *const i64,
    codes: *const u16,
    totals: *const i64,
    kept: *const u8,
    /// the joins not met before this batch: kind, spelling, surface, each ended by a NUL
    made: *const u8,
}

fn text<'a>(at: *const u8, len: usize) -> &'a str {
    if len == 0 {
        return "";
    }
    std::str::from_utf8(unsafe { from_raw_parts(at, len) }).unwrap_or("")
}

#[no_mangle]
pub extern "C" fn walk_new(spellings: *const u8, spellings_len: usize, zh: i32, switches: i32, longest: usize,
                           counted: *const u8, counted_len: usize) -> *mut Walk {
    catch_unwind(|| {
        let on = |bit: i32| switches & bit != 0;
        Box::into_raw(Box::new(Walk {
            joins: Joins::new(text(spellings, spellings_len), zh != 0, (on(1), on(2), on(4)), longest,
                              text(counted, counted_len)),
            unpack: Decompressor::new(),
            room: vec![0; 1 << 16],
            told: 0,
            made: String::new(),
            base: Vec::new(),
            starts: Vec::new(),
            file_of: Vec::new(),
            ids: Vec::new(),
            raw: Vec::new(),
            text_at: Vec::new(),
            codes: Vec::new(),
            totals: Vec::new(),
            kept: Vec::new(),
            place: Vec::new(),
            types: HashMap::new(),
        }))
    })
    .unwrap_or(std::ptr::null_mut())
}

/// # Safety
/// `walk` came from `walk_new` and is not used again.
#[no_mangle]
pub unsafe extern "C" fn walk_free(walk: *mut Walk) {
    if !walk.is_null() {
        drop(Box::from_raw(walk));
    }
}

/// `files` rows read: `blobs` / `sizes` four a row (names, texts, ids, words; null: the row has none), `blank` the
/// sentences to hold no words (songs), row r's `blank_ends[r - 1]..blank_ends[r]`. 0, or 1 + the first row that can't
/// be read (then the batch is nothing), or -1.
///
/// # Safety
/// Every pointer holds what is said of it; `out` is written.
#[no_mangle]
pub unsafe extern "C" fn walk_read(walk: *mut Walk, files: usize, blobs: *const *const u8, sizes: *const usize,
                                   blank: *const i32, blank_ends: *const i64, out: *mut Batch) -> i64 {
    let walk = &mut *walk;
    let (blobs, sizes) = (from_raw_parts(blobs, files * 4), from_raw_parts(sizes, files * 4));
    let blank_ends = from_raw_parts(blank_ends, files);
    let blob = |i: usize| if blobs[i].is_null() { &[][..] } else { from_raw_parts(blobs[i], sizes[i]) };
    let done = catch_unwind(AssertUnwindSafe(|| {
        walk.clear();
        let mut from = 0;
        for f in 0..files {
            let to = blank_ends[f] as usize;
            let songs = if to > from { from_raw_parts(blank.add(from), to - from) } else { &[][..] };
            from = to;
            if walk.file(f as i64, [blob(4 * f), blob(4 * f + 1), blob(4 * f + 2), blob(4 * f + 3)], songs).is_none() {
                return 1 + f as i64;
            }
        }
        walk.tell();
        0
    }));
    let w = &*walk;
    *out = Batch {
        sentences: w.totals.len() as i64,
        tokens: w.ids.len() as i64,
        bytes: w.raw.len() as i64,
        made_bytes: w.made.len() as i64,
        base: w.base.as_ptr(),
        starts: w.starts.as_ptr(),
        file_of: w.file_of.as_ptr(),
        ids: w.ids.as_ptr(),
        raw: w.raw.as_ptr(),
        text_at: w.text_at.as_ptr(),
        codes: w.codes.as_ptr(),
        totals: w.totals.as_ptr(),
        kept: w.kept.as_ptr(),
        made: w.made.as_ptr(),
    };
    done.unwrap_or(-1)
}

/// How many characters each asked text holds, and its CRC-32 (zlib's), written at its sentence's place.
///
/// # Safety
/// `text_at` holds every asked sentence's start and end in `raw`; `chars` / `hashes` have a place for each.
#[no_mangle]
pub unsafe extern "C" fn walk_texts(raw: *const u8, text_at: *const i64, asked: *const i64, n: usize,
                                    chars: *mut i64, hashes: *mut u32) {
    for &s in if n == 0 { &[][..] } else { from_raw_parts(asked, n) } {
        let (a, z) = (*text_at.add(s as usize) as usize, *text_at.add(s as usize + 1) as usize);
        let text = if z > a { from_raw_parts(raw.add(a), z - a) } else { &[][..] };
        *chars.add(s as usize) = text.iter().filter(|&&b| b & 0xC0 != 0x80).count() as i64;
        let mut crc = Crc::new();
        crc.update(text);
        *hashes.add(s as usize) = crc.sum();
    }
}

/// A row's column unpacked into `room`; its length.
fn unpacked(unpack: &mut Decompressor, room: &mut Vec<u8>, blob: &[u8]) -> Option<usize> {
    loop {
        match unpack.zlib_decompress(blob, room) {
            Ok(n) => return Some(n),
            Err(DecompressionError::InsufficientSpace) if room.len() < LARGEST => room.resize(room.len() * 2, 0),
            Err(_) => return None,
        }
    }
}

fn i32_at(b: &[u8], i: usize) -> i32 {
    i32::from_le_bytes([b[4 * i], b[4 * i + 1], b[4 * i + 2], b[4 * i + 3]])
}

impl Walk {
    fn clear(&mut self) {
        self.base.clear();
        self.starts.clear();
        self.file_of.clear();
        self.ids.clear();
        self.raw.clear();
        self.text_at.clear();
        self.codes.clear();
        self.totals.clear();
        self.kept.clear();
        self.base.push(0);
        self.starts.push(0);
        self.text_at.push(0);
        self.made.clear();
    }

    /// The joins made since the last time, as text.
    fn tell(&mut self) {
        for (kind, spelling, surface) in &self.joins.made[self.told..] {
            self.made.push(*kind as char);
            for part in ["\0", spelling, "\0", surface, "\0"] {
                self.made.push_str(part);
            }
        }
        self.told = self.joins.made.len();
    }

    fn file(&mut self, f: i64, [names, texts, ids, words]: [&[u8]; 4], songs: &[i32]) -> Option<()> {
        // the texts
        let size = unpacked(&mut self.unpack, &mut self.room, texts)?;
        let raw = &self.room[..size];
        if size < 4 {
            return None;
        }
        let n = usize::try_from(i32_at(raw, 0)).ok()?;
        let body = 4 * (n + 1);
        if n == 0 || size < body || i32_at(raw, n) as i64 != (size - body) as i64 {
            return None;
        }
        let (shift, mut last) = (self.raw.len() as i64, 0);
        for i in 1..=n {
            let end = i32_at(raw, i);
            if end < last {
                return None;
            }
            last = end;
            self.text_at.push(shift + end as i64);
        }
        self.raw.extend_from_slice(&raw[body..]);

        // the names' joins, by sentence
        let mut joins = Vec::new();
        if self.joins.on && !names.is_empty() {
            let size = unpacked(&mut self.unpack, &mut self.room, names)?;
            joins = self.joins.chosen(names::spans(&self.room[..size])?, n as i64);
        }

        // the tokens, each sentence's joins made in it; a song's sentences hold none
        let size = unpacked(&mut self.unpack, &mut self.room, ids)?;
        let row = &self.room[..size];
        if size % 4 != 0 || size < 4 * (n + 2) || i32_at(row, 0) as i64 != n as i64 || i32_at(row, 1) != 0 {
            return None;
        }
        let (tokens, here) = (size / 4 - (n + 2), self.starts.len() - 1);
        if i32_at(row, n + 1) as i64 != tokens as i64 {
            return None;
        }
        let first = self.ids.len();
        let (mut next, mut song) = (0, songs.iter().peekable());
        for s in 0..n {
            let (lo, hi) = (i32_at(row, 1 + s), i32_at(row, 2 + s));
            if lo < 0 || hi < lo || hi as usize > tokens {
                return None;
            }
            let ids = row[4 * (n + 2 + lo as usize)..4 * (n + 2 + hi as usize)]
                .chunks_exact(4)
                .map(|c| i32::from_le_bytes([c[0], c[1], c[2], c[3]]));
            let mut at = 0;
            let blank = song.next_if(|&&no| no as usize == s).is_some();
            let from = next;
            while next < joins.len() && joins[next].s == s as i64 {
                next += 1;
            }
            if blank {
            } else if from == next {
                self.ids.extend(ids);
            } else {
                for join in &joins[from..next] {
                    if join.a < at || join.b < join.a || join.b > (hi - lo) as i64 {
                        return None;
                    }
                    self.ids.extend(ids.clone().skip(at as usize).take((join.a - at) as usize));
                    self.ids.push(-1 - join.made as i32);
                    at = join.b;
                }
                self.ids.extend(ids.skip(at as usize));
            }
            self.starts.push(self.ids.len() as i64);
            self.file_of.push(f);
        }
        if next != joins.len() || song.next().is_some() || self.ids[first..].iter().any(|&id| id == 0) {
            return None;
        }

        // the numbers the indexer kept of each line, where its tokens are still the ones it counted
        self.codes.resize(self.ids.len(), 0);
        let good = if words.is_empty() { None } else { self.words(words, n, here, &joins) };
        if good.is_none() {
            self.codes[first..].fill(0);
            self.totals.resize(here + n, 0);
            self.totals[here..].fill(0);
            self.kept.resize(here + n, 0);
            self.kept[here..].fill(0);
        }
        self.base.push(self.totals.len() as i64);
        Some(())
    }

    fn words(&mut self, blob: &[u8], n: usize, here: usize, joins: &[names::Join]) -> Option<()> {
        let size = unpacked(&mut self.unpack, &mut self.room, blob)?;
        let row = &self.room[..size];
        let u16_at = |at: usize| u16::from_le_bytes([row[at], row[at + 1]]);
        if size < 6 + 6 * n || u16_at(0) != WORDS_RULE {
            return None;
        }
        let u32_at = |at: usize| u32::from_le_bytes([row[at], row[at + 1], row[at + 2], row[at + 3]]) as usize;
        let codes = &row[6 + 6 * n..];
        if u32_at(2) != n || codes.len() % 2 != 0 || u32_at(6 + 4 * (n - 1)) != codes.len() / 2 {
            return None;
        }
        let (mut was, mut join) = (0, joins.iter().peekable());
        for s in 0..n {
            let (end, total) = (u32_at(6 + 4 * s), u16_at(6 + 4 * n + 2 * s));
            if end < was || end > codes.len() / 2 {
                return None;
            }
            let mut joined = false;
            while join.next_if(|j| j.s == s as i64).is_some() {
                joined = true;
            }
            let (lo, hi) = (self.starts[here + s] as usize, self.starts[here + s + 1] as usize);
            let same = !joined && hi - lo == end - was;
            if same {
                for (code, c) in self.codes[lo..hi].iter_mut().zip(codes[2 * was..2 * end].chunks_exact(2)) {
                    *code = u16::from_le_bytes([c[0], c[1]]);
                }
            }
            self.totals.push(total as i64);
            self.kept.push((same && total != UNCOUNTED) as u8);
            was = end;
        }
        Some(())
    }
}

/// The interface's version (`walk_native.VERSION`).
#[no_mangle]
pub extern "C" fn walk_version() -> i32 {
    1
}

/// What a file's tokens add up to. By file: `totals` the tokens of class `known.0` or more, `knowns` those of
/// `known.0..=known.1`, and its words in the order first met (`words`, up to `ends[f]`) with each one's uses. By
/// sentence: does it `hold` a counted token?
///
/// # Safety
/// `kid` / `cls` hold every token, `starts` / `base` the batch's; `words` / `uses` have room for every token.
#[no_mangle]
pub unsafe extern "C" fn walk_files(walk: *mut Walk, kid: *const i32, cls: *const u8, starts: *const i64,
                                    base: *const i64, files: usize, words_known: usize, lowest: u8, highest: u8,
                                    holds: *mut u8, totals: *mut i64, knowns: *mut i64, words: *mut i32,
                                    uses: *mut i32, ends: *mut i64) {
    let place = &mut (*walk).place; // a word's place in the file it was last met in, 1 up; 0: not in this file
    if place.len() < words_known {
        place.resize(words_known, 0);
    }
    let mut n = 0;
    for f in 0..files {
        let (first, mut total, mut known) = (n, 0, 0);
        for s in *base.add(f) as usize..*base.add(f + 1) as usize {
            let before = total;
            for t in *starts.add(s) as usize..*starts.add(s + 1) as usize {
                let (k, c) = (*kid.add(t), *cls.add(t));
                total += (c >= lowest) as i64;
                known += (c >= lowest && c <= highest) as i64;
                let at = &mut place[k as usize];
                if *at == 0 {
                    *words.add(n) = k;
                    *uses.add(n) = 0;
                    n += 1;
                    *at = (n - first) as u32;
                }
                *uses.add(first + *at as usize - 1) += 1;
            }
            *holds.add(s) = (total > before) as u8;
        }
        for i in first..n {
            place[*words.add(i) as usize] = 0;
        }
        *totals.add(f) = total;
        *knowns.add(f) = known;
        *ends.add(f) = n as i64;
    }
}

const GRAMMAR: u8 = 1; // the token's lemma is a grammar word, or its surface holds no letter
const PARTICLE: u8 = 2; // its lemma is a particle
const HELPER: u8 = 4; // its lemma is a helping verb
const AFTER_TE: u8 = 8; // its surface is て, で, …
const NUMERALS: &str = "〇一二三四五六七八九十百千万億兆"; // sentence_table._NUMERALS
const LINKS: [char; 4] = ['・', '･', '＝', '=']; // sentence_table._NAME_LINKS

/// `n` types to count lines by (`walk_recount`): each one's `flags` and surface (`text`, up to `ends[i]`).
///
/// # Safety
/// Every pointer holds what is said of it.
#[no_mangle]
pub unsafe extern "C" fn walk_types(walk: *mut Walk, ids: *const i32, flags: *const u8, surfaces: *const u8,
                                    ends: *const i64, n: usize) {
    let mut from = 0;
    for i in 0..n {
        let to = *ends.add(i) as usize;
        (*walk).types.insert(*ids.add(i), (*flags.add(i), text(surfaces.add(from), to - from).to_string()));
        from = to;
    }
}

/// The lines `asked` counted as `sentence_table.LineWords` counts them with no person: each one's codes, total and
/// `kept`. One it can't say so of (a name of several pieces, a number only Python knows for one, a very long line)
/// stays as it was.
///
/// # Safety
/// The arrays are a batch's; every type in the lines was given to `walk_types`.
#[no_mangle]
pub unsafe extern "C" fn walk_recount(walk: *const Walk, asked: *const i64, n: usize, starts: *const i64,
                                      ids: *const i32, raw: *const u8, text_at: *const i64, codes: *mut u16,
                                      totals: *mut i64, kept: *mut u8) {
    let mut made: Vec<u16> = Vec::new();
    for i in 0..n {
        let s = *asked.add(i) as usize;
        let (lo, hi) = (*starts.add(s) as usize, *starts.add(s + 1) as usize);
        let (a, z) = (*text_at.add(s) as usize, *text_at.add(s + 1) as usize);
        let line = text(raw.add(a), z - a);
        made.clear();
        if hi > lo && line_words(&(*walk).types, from_raw_parts(ids.add(lo), hi - lo), line, &mut made).is_some() {
            let total = made.iter().filter(|&&c| c & 1 != 0).count();
            if total < UNCOUNTED as usize {
                std::ptr::copy_nonoverlapping(made.as_ptr(), codes.add(lo), hi - lo);
                *totals.add(s) = total as i64;
                *kept.add(s) = 1;
            }
        }
    }
}

fn line_words(types: &HashMap<i32, (u8, String)>, ids: &[i32], line: &str, out: &mut Vec<u16>) -> Option<()> {
    let linked = line.contains(LINKS);
    let (mut pos, mut before) = (0, 0u8);
    let (mut seen, mut chars) = (0, 0); // the characters of line[..seen]
    for (i, id) in ids.iter().enumerate() {
        let (flags, surface) = types.get(id)?;
        let start = pos;
        let mut a = pos;
        if let Some(found) = line[pos..].find(surface.as_str()) {
            a = pos + found;
            pos = a + surface.len();
        } // else a token the line's text doesn't hold: here
        if linked && i > 0 {
            let mut gap = line[start..a].chars();
            if matches!((gap.next(), gap.next()), (Some(c), None) if LINKS.contains(&c)) {
                return None; // may be one name
            }
        }
        chars += line[seen..a].chars().count();
        seen = a;
        if chars >= 1 << 15 {
            return None;
        }
        let mut one = surface.chars();
        let counts = if flags & GRAMMAR != 0 {
            false
        } else if flags & HELPER != 0 && i > 0 && a == start && before & (PARTICLE | AFTER_TE) == PARTICLE | AFTER_TE {
            false
        } else if one.next().is_some() && one.next().is_none() && a > 0 {
            let c = line[..a].chars().next_back()?;
            if c.is_ascii_digit() || ('０'..='９').contains(&c) || NUMERALS.contains(c) {
                false
            } else if c.is_numeric() {
                return None;
            } else {
                true
            }
        } else {
            true
        };
        out.push((chars as u16) << 1 | counts as u16);
        before = *flags;
    }
    Some(())
}
