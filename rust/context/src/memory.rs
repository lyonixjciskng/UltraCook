use crate::wire::{decode, sha256, timestamp, Failure, Outcome, Pin, Request};
use serde::{Deserialize, Serialize};
use std::collections::HashSet;
use std::fs;
use std::path::{Path, PathBuf};

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Catalog {
    schema: String,
    project_id: String,
    manifests: Vec<FilePin>,
    sources: Vec<Source>,
    templates: Vec<FilePin>,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct FilePin {
    pin: Pin,
    path: String,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Manifest {
    sources: Vec<Pin>,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Source {
    pin: Pin,
    path: String,
    available_at: String,
    sharing: Option<Sharing>,
    lines: Vec<Line>,
}

#[derive(Clone, Copy, Deserialize)]
#[serde(rename_all = "snake_case")]
enum Sharing {
    LocalNonsecret,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Line {
    number: usize,
    end: Option<usize>,
    symbol: Option<String>,
    #[serde(default)]
    required: bool,
    claim: Option<Claim>,
    mode: Option<EvidenceMode>,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum EvidenceMode {
    Verbatim,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct Claim {
    pub number: String,
    pub unit: String,
    pub prohibition: String,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct Candidate {
    pub source: Pin,
    pub locator: String,
    pub excerpt: String,
    pub citation: String,
    pub claim: Option<Claim>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub mode: Option<EvidenceMode>,
    pub matched_terms: usize,
    #[serde(skip)]
    pub position: Position,
    #[serde(skip)]
    pub required: bool,
}

#[derive(Clone, Debug, Default, Eq, PartialEq, Serialize)]
pub struct Position {
    path: String,
    #[serde(skip_serializing_if = "Option::is_none")]
    symbol: Option<String>,
    start_line: usize,
    end_line: usize,
    byte_start: usize,
    byte_end: usize,
}

#[derive(Clone, Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct Template {
    pub schema: String,
    pub roles: Vec<String>,
    pub styles: Vec<Style>,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct Style {
    pub task_intro: String,
    pub evidence_intro: String,
    pub reverse_requirements: bool,
}

#[derive(Debug, Serialize)]
pub struct TemplateOption {
    pub pin: Pin,
    pub body: Template,
}

pub struct SearchResults {
    pub candidates: Vec<Candidate>,
    pub templates: Vec<TemplateOption>,
}

pub trait MemoryPort {
    fn search(&self, request: &Request, compact: bool) -> Outcome<SearchResults>;
}

pub struct FileMemory {
    root: PathBuf,
    catalog: Catalog,
}

impl FileMemory {
    pub fn open(path: &Path) -> Outcome<Self> {
        let path = path.canonicalize().map_err(|_| {
            Failure::unavailable(
                "catalog_unavailable",
                "Cannot locate the configured catalog.",
            )
        })?;
        let bytes = fs::read(&path).map_err(|_| {
            Failure::unavailable("catalog_unavailable", "Cannot read the configured catalog.")
        })?;
        let catalog: Catalog = decode(&bytes, "catalog_invalid")?;
        if catalog.schema != "context.local-catalog/1" {
            return Err(Failure::invalid(
                "catalog_invalid",
                "Unsupported catalog format.",
            ));
        }
        let root = path.parent().expect("catalog is a file").to_owned();
        Ok(Self { root, catalog })
    }

    fn read_pinned(&self, path: &str, pin: &Pin, kind: &str) -> Outcome<Vec<u8>> {
        if !pin.valid()
            || !path.split('/').all(|part| {
                !part.is_empty()
                    && !part.starts_with('.')
                    && !part.ends_with('.')
                    && part
                        .bytes()
                        .all(|b| b.is_ascii_alphanumeric() || b"_.-".contains(&b))
            })
        {
            return Err(Failure::invalid(
                "catalog_invalid",
                "Invalid local path or artifact pin.",
            ));
        }
        let actual = self.root.join(path).canonicalize().map_err(|_| {
            Failure::unavailable(
                "artifact_unavailable",
                format!("Cannot locate {kind} {}.", pin.id),
            )
        })?;
        if !actual.starts_with(&self.root) || !actual.is_file() {
            return Err(Failure::denied(
                "artifact_out_of_scope",
                "Artifact resolves outside the catalog directory or is not a file.",
            ));
        }
        let bytes = fs::read(actual).map_err(|_| {
            Failure::unavailable(
                "artifact_unavailable",
                format!("Cannot read {kind} {}.", pin.id),
            )
        })?;
        if sha256(&bytes) != pin.sha256 {
            return Err(Failure::invalid(
                match kind {
                    "source" => "source_sha_mismatch",
                    "manifest" => "manifest_sha_mismatch",
                    _ => "template_sha_mismatch",
                },
                format!(
                    "Bytes of {kind} {} version {} do not match the pin.",
                    pin.id, pin.version
                ),
            ));
        }
        Ok(bytes)
    }

    fn allowed_pins(&self, request: &Request) -> Outcome<Vec<Pin>> {
        let scope = &request.payload.scope;
        let mut pins = scope.allowed_sources.clone();
        for allowed in &scope.allowed_manifests {
            let entry = unique(
                self.catalog
                    .manifests
                    .iter()
                    .filter(|item| &item.pin == allowed),
                "manifest_not_allowed",
            )?;
            let bytes = self.read_pinned(&entry.path, allowed, "manifest")?;
            let manifest: Manifest = decode(&bytes, "manifest_invalid")?;
            if !manifest.sources.iter().all(Pin::valid) {
                return Err(Failure::invalid(
                    "manifest_invalid",
                    "Manifest contains an invalid artifact pin.",
                ));
            }
            pins.extend(manifest.sources);
        }
        let mut seen = HashSet::new();
        pins.retain(|pin| seen.insert(pin.clone()));
        Ok(pins)
    }

    fn read_candidates(
        &self,
        pin: &Pin,
        cutoff: &(i64, String),
        terms: &HashSet<String>,
        compact: bool,
    ) -> Outcome<Vec<Candidate>> {
        let entry = unique(
            self.catalog.sources.iter().filter(|item| &item.pin == pin),
            "source_not_allowed",
        )?;
        if compact && entry.sharing.is_none() {
            return Err(Failure::denied(
                "source_not_cleared",
                "Compact context requires an explicit local_nonsecret source declaration.",
            ));
        }
        let available = timestamp(&entry.available_at).ok_or_else(|| {
            Failure::invalid("catalog_invalid", "Invalid source availability timestamp.")
        })?;
        if &available > cutoff {
            return Err(Failure::denied(
                "source_after_cutoff",
                "Source revision became available after scope.as_of.",
            ));
        }
        let bytes = self.read_pinned(&entry.path, pin, "source")?;
        let text = std::str::from_utf8(&bytes)
            .map_err(|_| Failure::invalid("source_invalid", "Pinned source must be UTF-8."))?;
        let mut offset = 0;
        let lines: Vec<_> = text
            .split_inclusive('\n')
            .map(|line| {
                let start = offset;
                offset += line.len();
                let body = line
                    .strip_suffix("\r\n")
                    .or_else(|| line.strip_suffix('\n'))
                    .unwrap_or(line);
                (start, start + body.len())
            })
            .collect();
        let mut seen = HashSet::new();
        entry
            .lines
            .iter()
            .map(|line| {
                let n = line.number;
                let end = line.end.unwrap_or(n);
                let span = n
                    .checked_sub(1)
                    .and_then(|index| lines.get(index))
                    .zip(end.checked_sub(1).and_then(|index| lines.get(index)))
                    .filter(|_| end >= n && seen.insert((n, end)))
                    .ok_or_else(|| {
                        Failure::invalid(
                            "source_locator_invalid",
                            "Pinned line range is missing, reversed, or duplicated.",
                        )
                    })?;
                let byte_start = span.0 .0;
                let byte_end = span.1 .1;
                let excerpt = &text[byte_start..byte_end];
                if excerpt.trim().is_empty() {
                    return Err(Failure::invalid(
                        "source_locator_invalid",
                        "Pinned range is blank.",
                    ));
                }
                if let Some(symbol) = &line.symbol {
                    // shortcut: check the final identifier lexically, use a parsed index for symbol resolution.
                    let name = symbol.rsplit("::").next().unwrap_or("");
                    if symbol.trim() != symbol
                        || name.is_empty()
                        || !excerpt
                            .split(|c: char| !c.is_alphanumeric() && c != '_')
                            .any(|word| word == name)
                    {
                        return Err(Failure::invalid(
                            "source_symbol_mismatch",
                            "Catalog symbol is absent from the pinned range.",
                        ));
                    }
                }
                if let Some(claim) = &line.claim {
                    if line.mode.is_some() {
                        return Err(Failure::invalid(
                            "source_claim_mismatch",
                            "A source line cannot be both structured and verbatim.",
                        ));
                    }
                    // The complete source line is always emitted. Structured anchors must also be
                    // present, separated from adjacent letters/digits, in those exact source bytes.
                    if [&claim.number, &claim.unit, &claim.prohibition]
                        .iter()
                        .any(|s| s.trim().is_empty())
                        || !has_anchor(excerpt, &format!("{} {}", claim.number, claim.unit), true)
                        || !has_anchor(excerpt, &claim.prohibition, false)
                    {
                        return Err(Failure::invalid(
                            "source_claim_mismatch",
                            "Structured quantity or prohibition is not present on the pinned line.",
                        ));
                    }
                }
                if line.required
                    && line.claim.is_none()
                    && line.mode != Some(EvidenceMode::Verbatim)
                {
                    return Err(Failure::invalid(
                        "catalog_invalid",
                        "Required ranges must be structured or verbatim.",
                    ));
                }
                let (locator, citation) = if n == end {
                    (
                        format!("line:{n}"),
                        format!(
                            "[{}, версия {}, строка {n}]({}#L{n})",
                            pin.id, pin.version, entry.path
                        ),
                    )
                } else {
                    (
                        format!("lines:{n}-{end}"),
                        format!(
                            "[{}, версия {}, строки {n}–{end}]({}#L{n}-L{end})",
                            pin.id, pin.version, entry.path
                        ),
                    )
                };
                Ok(Candidate {
                    source: pin.clone(),
                    locator,
                    excerpt: excerpt.into(),
                    citation,
                    claim: line.claim.clone(),
                    mode: line.mode,
                    matched_terms: words(excerpt)
                        .collect::<HashSet<_>>()
                        .intersection(terms)
                        .count(),
                    position: Position {
                        path: entry.path.clone(),
                        symbol: line.symbol.clone(),
                        start_line: n,
                        end_line: end,
                        byte_start,
                        byte_end,
                    },
                    required: line.required,
                })
            })
            .collect()
    }
}

impl MemoryPort for FileMemory {
    fn search(&self, request: &Request, compact: bool) -> Outcome<SearchResults> {
        let scope = &request.payload.scope;
        if scope.project_id != self.catalog.project_id || scope.audience != "local" {
            return Err(Failure::denied(
                "scope_not_supported",
                "This catalog serves only its own project and the local audience.",
            ));
        }
        let terms = words(&request.payload.task.goal).collect();
        let cutoff = timestamp(&scope.as_of).expect("validated request timestamp");
        let mut candidates = Vec::new();
        for pin in self.allowed_pins(request)? {
            candidates.extend(self.read_candidates(&pin, &cutoff, &terms, compact)?);
        }
        candidates.sort_by_key(|candidate| std::cmp::Reverse(candidate.matched_terms));
        let mut templates = Vec::new();
        let mut seen = HashSet::new();
        for entry in &self.catalog.templates {
            if !seen.insert(&entry.pin) {
                return Err(Failure::invalid(
                    "catalog_invalid",
                    "Duplicate template pin.",
                ));
            }
            let bytes = self.read_pinned(&entry.path, &entry.pin, "template")?;
            let body: Template = decode(&bytes, "template_invalid")?;
            if body.schema != "context.prompt-template/1" {
                return Err(Failure::invalid(
                    "template_invalid",
                    "Unsupported prompt template format.",
                ));
            }
            if body.roles.contains(&request.payload.target.role) {
                templates.push(TemplateOption {
                    pin: entry.pin.clone(),
                    body,
                });
            }
        }
        Ok(SearchResults {
            candidates,
            templates,
        })
    }
}

fn unique<T>(mut items: impl Iterator<Item = T>, missing: &'static str) -> Outcome<T> {
    let first = items.next().ok_or_else(|| {
        Failure::denied(
            missing,
            "The exact requested pin is absent from the configured catalog.",
        )
    })?;
    if items.next().is_some() {
        return Err(Failure::invalid(
            "catalog_invalid",
            "Duplicate artifact pin.",
        ));
    }
    Ok(first)
}

fn words(text: &str) -> impl Iterator<Item = String> + '_ {
    text.split(|c: char| !c.is_alphanumeric())
        .filter(|s| !s.is_empty())
        .map(str::to_lowercase)
}

fn has_anchor(text: &str, anchor: &str, quantity: bool) -> bool {
    text.match_indices(anchor).any(|(index, hit)| {
        let before = text[..index].chars().next_back();
        let after = text[index + hit.len()..].chars().next();
        !before.is_some_and(|c| char::is_alphanumeric(c) || (quantity && "+-−,.".contains(c)))
            && !after.is_some_and(char::is_alphanumeric)
    })
}
