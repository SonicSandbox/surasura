//! The library's name joins of a file (app/names.py: `chosen`, `choose`, `_cut`): which recorded candidates the tables
//! make one token. The same choices, read straight from the file's record.
use std::collections::HashMap;

/// One recorded candidate: tokens a..b of a sentence, at pieces i..j of its tagger line.
pub struct Span {
    pub s: i64,
    i: i64,
    j: i64,
    a: i64,
    b: i64,
    kind: u8,
    spelling: String,
    surface: Surface,
    kinds: Vec<char>,
}

enum Surface {
    AsSpelled,
    Text(String),
    Pieces(Vec<String>),
}

/// A join made: tokens a..b of sentence s become the one token `id` (an index into `Joins::made`).
pub struct Join {
    pub s: i64,
    pub a: i64,
    pub b: i64,
    pub made: usize,
}

#[derive(Default)]
pub struct Joins {
    tables: HashMap<(u8, String), ()>,
    zh: bool,
    pub on: bool,
    recurring: bool,
    kanji: bool,
    terms: bool,
    longest: usize,
    counted: Vec<char>,
    /// each different join met: its token, asked of the caller the first time
    known: HashMap<(u8, String, String), usize>,
    pub made: Vec<(u8, String, String)>,
}

impl Joins {
    /// `spellings`: each table's, "k", "j" or "w" first, a line each.
    pub fn new(spellings: &str, zh: bool, switches: (bool, bool, bool), longest: usize, counted: &str) -> Joins {
        let mut tables = HashMap::new();
        for line in spellings.split('\n').filter(|l| !l.is_empty()) {
            tables.insert((line.as_bytes()[0], line[1..].to_string()), ());
        }
        let on = !tables.is_empty() && (switches.0 || switches.1 || switches.2);
        Joins { tables, zh, on, recurring: switches.0, kanji: switches.1, terms: switches.2, longest,
                counted: counted.chars().collect(), ..Default::default() }
    }

    fn holds(&self, kind: u8, spelling: String) -> bool {
        self.tables.contains_key(&(kind, spelling))
    }

    fn token(&mut self, kind: u8, spelling: String, surface: String) -> usize {
        let key = (kind, spelling, surface);
        if let Some(&at) = self.known.get(&key) {
            return at;
        }
        let at = self.made.len();
        self.made.push(key.clone());
        self.known.insert(key, at);
        at
    }

    /// The joins of a file of `n` sentences, in the sentences' order, each sentence's from the left.
    pub fn chosen(&mut self, spans: Vec<Span>, n: i64) -> Vec<Join> {
        let mut out = Vec::new();
        let mut by_sentence: Vec<Vec<Span>> = Vec::new();
        let mut place: HashMap<i64, usize> = HashMap::new();
        for span in spans {
            if span.s >= n {
                continue;
            }
            let at = *place.entry(span.s).or_insert_with(|| {
                by_sentence.push(Vec::new());
                by_sentence.len() - 1
            });
            by_sentence[at].push(span);
        }
        by_sentence.sort_by_key(|spans| spans[0].s);
        for spans in by_sentence {
            // (i, j, a, b, kind, spelling, surface), in the order `choose` puts them before its last sort
            let mut chosen: Vec<(i64, i64, i64, i64, u8, String, String)> = Vec::new();
            let whole = |c: &Span| match &c.surface {
                Surface::Text(text) if !text.is_empty() => text.clone(),
                _ => c.spelling.clone(),
            };
            if self.recurring {
                for c in spans.iter().filter(|c| c.kind == b'k') {
                    if self.holds(b'k', c.spelling.clone()) {
                        chosen.push((c.i, c.j, c.a, c.b, b'k', c.spelling.clone(), whole(c)));
                    }
                }
            }
            if self.kanji {
                let taken: Vec<(i64, i64)> = chosen.iter().map(|c| (c.0, c.1)).collect();
                let mut names: Vec<&Span> =
                    spans.iter().filter(|c| c.kind == b'j' && self.holds(b'j', c.spelling.clone())).collect();
                names.sort_by_key(|c| (c.i, -c.j));
                let mut end = 0;
                for c in names {
                    if c.i < end || taken.iter().any(|&(a, b)| c.i < b && a < c.j) {
                        continue;
                    }
                    end = c.j;
                    chosen.push((c.i, c.j, c.a, c.b, b'j', c.spelling.clone(), whole(c)));
                }
            }
            if self.terms {
                let taken: Vec<(i64, i64)> = chosen.iter().map(|c| (c.0, c.1)).collect();
                for c in spans.iter().filter(|c| c.kind == b'w') {
                    let letters: Vec<char> = c.spelling.chars().collect();
                    for (start, end) in stretches(c.i, c.j, &taken) {
                        if self.zh {
                            let mut a = start;
                            while a + 1 < end {
                                let mut b = end.min(a + self.longest);
                                while b > a + 1 && !self.cut_holds(&letters, a, b) {
                                    b -= 1;
                                }
                                if b > a + 1 {
                                    chosen.push(self.term(c, &letters, a, b));
                                    a = b;
                                } else {
                                    a += 1;
                                }
                            }
                        } else if end - start >= 2 && self.cut_holds(&letters, start, end) {
                            chosen.push(self.term(c, &letters, start, end));
                        }
                    }
                }
            }
            chosen.sort_by_key(|c| (c.0, c.1));
            for (_i, _j, a, b, kind, spelling, surface) in chosen {
                let made = self.token(kind, spelling, surface);
                out.push(Join { s: spans[0].s, a, b, made });
            }
        }
        out
    }

    fn cut_holds(&self, letters: &[char], a: usize, b: usize) -> bool {
        b <= letters.len() && self.holds(b'w', letters[a..b].iter().collect())
    }

    /// A stretch of a run: its counted tokens and its text, cut out of the run's.
    fn term(&self, c: &Span, letters: &[char], start: usize, end: usize)
            -> (i64, i64, i64, i64, u8, String, String) {
        let counted = |x: usize, y: usize| {
            c.kinds[x.min(c.kinds.len())..y.min(c.kinds.len())].iter().filter(|k| self.counted.contains(k)).count() as i64
        };
        let a = c.a + counted(0, start);
        let spelling: String = letters[start..end].iter().collect();
        let surface = match &c.surface {
            Surface::Pieces(pieces) => pieces[start.min(pieces.len())..end.min(pieces.len())].concat(),
            Surface::Text(text) if !text.is_empty() => text.chars().skip(start).take(end - start).collect(),
            _ => spelling.clone(),
        };
        (c.i + start as i64, c.i + end as i64, a, a + counted(start, end), b'w', spelling, surface)
    }
}

/// Each part of the run [i, j) no pair of `taken` covers, as offsets into it.
fn stretches(i: i64, j: i64, taken: &[(i64, i64)]) -> Vec<(usize, usize)> {
    let (mut out, mut start) = (Vec::new(), None);
    for k in i..=j {
        let free = k < j && !taken.iter().any(|&(a, b)| a <= k && k < b);
        match (free, start) {
            (true, None) => start = Some(k),
            (false, Some(from)) => {
                out.push(((from - i) as usize, (k - i) as usize));
                start = None;
            }
            _ => {}
        }
    }
    out
}

/// A record's "s" (its spans), read from its JSON; everything else is passed over. None: not the JSON it should be.
pub fn spans(json: &[u8]) -> Option<Vec<Span>> {
    let mut r = Reader { b: json, at: 0 };
    r.eat(b'{')?;
    if r.peek()? == b'}' {
        return Some(Vec::new());
    }
    let mut out = Vec::new();
    loop {
        let key = r.string()?;
        r.eat(b':')?;
        if key == "s" {
            out.clear();
            r.list(|r| {
                out.push(r.span()?);
                Some(())
            })?;
        } else {
            r.skip()?;
        }
        match r.next()? {
            b',' => {}
            b'}' => return Some(out),
            _ => return None,
        }
    }
}

struct Reader<'a> {
    b: &'a [u8],
    at: usize,
}

impl Reader<'_> {
    fn peek(&mut self) -> Option<u8> {
        while matches!(self.b.get(self.at)?, b' ' | b'\n' | b'\r' | b'\t') {
            self.at += 1;
        }
        Some(self.b[self.at])
    }

    fn next(&mut self) -> Option<u8> {
        let c = self.peek()?;
        self.at += 1;
        Some(c)
    }

    fn eat(&mut self, c: u8) -> Option<()> {
        (self.next()? == c).then_some(())
    }

    fn list(&mut self, mut each: impl FnMut(&mut Self) -> Option<()>) -> Option<()> {
        self.eat(b'[')?;
        if self.peek()? == b']' {
            self.at += 1;
            return Some(());
        }
        loop {
            each(self)?;
            match self.next()? {
                b',' => {}
                b']' => return Some(()),
                _ => return None,
            }
        }
    }

    fn number(&mut self) -> Option<i64> {
        self.peek()?;
        let from = self.at;
        while matches!(self.b.get(self.at), Some(b'-' | b'0'..=b'9')) {
            self.at += 1;
        }
        std::str::from_utf8(&self.b[from..self.at]).ok()?.parse().ok()
    }

    fn string(&mut self) -> Option<String> {
        self.eat(b'"')?;
        let from = self.at;
        while !matches!(self.b.get(self.at)?, b'"' | b'\\') {
            self.at += 1;
        }
        let mut out = std::str::from_utf8(&self.b[from..self.at]).ok()?.to_string();
        let mut high = 0u32;
        loop {
            let from = self.at;
            match *self.b.get(self.at)? {
                b'"' => {
                    self.at += 1;
                    return Some(out);
                }
                b'\\' => {
                    let c = *self.b.get(self.at + 1)?;
                    self.at += 2;
                    match c {
                        b'u' => {
                            let hex = std::str::from_utf8(self.b.get(self.at..self.at + 4)?).ok()?;
                            let code = u32::from_str_radix(hex, 16).ok()?;
                            self.at += 4;
                            if (0xD800..0xDC00).contains(&code) {
                                high = code;
                            } else if (0xDC00..0xE000).contains(&code) {
                                out.push(char::from_u32(0x10000 + ((high.checked_sub(0xD800)?) << 10)
                                                        + (code - 0xDC00))?);
                            } else {
                                out.push(char::from_u32(code)?);
                            }
                        }
                        b'n' => out.push('\n'),
                        b't' => out.push('\t'),
                        b'r' => out.push('\r'),
                        b'b' => out.push('\u{8}'),
                        b'f' => out.push('\u{c}'),
                        other => out.push(other as char),
                    }
                }
                _ => {
                    while !matches!(self.b.get(self.at)?, b'"' | b'\\') {
                        self.at += 1;
                    }
                    out.push_str(std::str::from_utf8(&self.b[from..self.at]).ok()?);
                }
            }
        }
    }

    fn skip(&mut self) -> Option<()> {
        let mut depth = 0;
        loop {
            match self.peek()? {
                b'"' => {
                    self.at += 1;
                    loop {
                        match *self.b.get(self.at)? {
                            b'\\' => self.at += 2,
                            b'"' => break,
                            _ => self.at += 1,
                        }
                    }
                    self.at += 1;
                }
                b'[' | b'{' => {
                    depth += 1;
                    self.at += 1;
                }
                b']' | b'}' => {
                    depth -= 1;
                    self.at += 1;
                }
                b',' | b':' => self.at += 1,
                _ => {
                    while !matches!(self.b.get(self.at)?, b',' | b']' | b'}') {
                        self.at += 1;
                    }
                }
            }
            if depth == 0 {
                return Some(());
            }
        }
    }

    fn span(&mut self) -> Option<Span> {
        self.eat(b'[')?;
        let mut numbers = [0i64; 5];
        for n in numbers.iter_mut() {
            *n = self.number()?;
            self.eat(b',')?;
        }
        let kind = self.string()?;
        self.eat(b',')?;
        let spelling = self.string()?;
        self.eat(b',')?;
        let surface = match self.peek()? {
            b'"' => Surface::Text(self.string()?),
            b'[' => {
                let mut pieces = Vec::new();
                self.list(|r| {
                    pieces.push(r.string()?);
                    Some(())
                })?;
                Surface::Pieces(pieces)
            }
            _ => {
                self.skip()?;
                Surface::AsSpelled
            }
        };
        let mut kinds = Vec::new();
        if self.peek()? == b',' {
            self.at += 1;
            if self.peek()? == b'"' {
                kinds = self.string()?.chars().collect();
            } else {
                self.skip()?;
            }
        }
        self.eat(b']')?;
        let [s, i, j, a, b] = numbers;
        Some(Span { s, i, j, a, b, kind: *kind.as_bytes().first()?, spelling, surface, kinds })
    }
}
