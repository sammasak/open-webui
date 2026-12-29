use std::collections::{BTreeMap, BTreeSet};

use jiff::Timestamp;
use jiff::civil::Date;
use jiff::tz::TimeZone;
use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

mod protocol;

pub use protocol::{BUILD, PROTOCOL_VERSION, call};

pub const COMMAND_VERSION: u64 = 1;

#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash, thiserror::Error)]
pub enum Error {
    #[error("stale_revision")]
    StaleRevision,
    #[error("invalid_interval")]
    InvalidInterval,
    #[error("unknown_field")]
    UnknownField,
    #[error("unknown_visit")]
    UnknownVisit,
    #[error("unknown_place")]
    UnknownPlace,
    #[error("unknown_mention")]
    UnknownMention,
    #[error("plan_mismatch")]
    PlanMismatch,
    #[error("unsupported_version")]
    UnsupportedVersion,
    #[error("unsupported_operation")]
    UnsupportedOperation,
    #[error("invalid_instant")]
    InvalidInstant,
    #[error("invalid_coordinate")]
    InvalidCoordinate,
    #[error("unknown_zone")]
    UnknownZone,
    #[error("duplicate_id")]
    DuplicateId,
    #[error("malformed")]
    Malformed,
}

impl Error {
    pub const ALL: [Self; 14] = [
        Self::StaleRevision,
        Self::InvalidInterval,
        Self::UnknownField,
        Self::UnknownVisit,
        Self::UnknownPlace,
        Self::UnknownMention,
        Self::PlanMismatch,
        Self::UnsupportedVersion,
        Self::UnsupportedOperation,
        Self::InvalidInstant,
        Self::InvalidCoordinate,
        Self::UnknownZone,
        Self::DuplicateId,
        Self::Malformed,
    ];

    #[must_use]
    pub const fn code(self) -> &'static str {
        match self {
            Self::StaleRevision => "stale_revision",
            Self::InvalidInterval => "invalid_interval",
            Self::UnknownField => "unknown_field",
            Self::UnknownVisit => "unknown_visit",
            Self::UnknownPlace => "unknown_place",
            Self::UnknownMention => "unknown_mention",
            Self::PlanMismatch => "plan_mismatch",
            Self::UnsupportedVersion => "unsupported_version",
            Self::UnsupportedOperation => "unsupported_operation",
            Self::InvalidInstant => "invalid_instant",
            Self::InvalidCoordinate => "invalid_coordinate",
            Self::UnknownZone => "unknown_zone",
            Self::DuplicateId => "duplicate_id",
            Self::Malformed => "malformed",
        }
    }
}

fn shape(error: &serde_json::Error) -> Error {
    if error.to_string().starts_with("unknown field") {
        Error::UnknownField
    } else {
        Error::Malformed
    }
}

macro_rules! id {
    ($name:ident) => {
        #[derive(Debug, Clone, PartialEq, Eq, PartialOrd, Ord, Hash, Serialize, Deserialize)]
        #[serde(transparent)]
        pub struct $name(String);

        impl $name {
            #[must_use]
            pub fn new(id: impl Into<String>) -> Self {
                Self(id.into())
            }

            #[must_use]
            pub fn as_str(&self) -> &str {
                &self.0
            }
        }
    };
}

id!(PlanId);
id!(PlaceId);
id!(VisitId);
id!(MentionId);

#[derive(Debug, Clone, Copy, PartialEq, Eq, PartialOrd, Ord, Hash)]
pub struct Revision(u64);

impl Serialize for Revision {
    fn serialize<S: serde::Serializer>(&self, serializer: S) -> Result<S::Ok, S::Error> {
        serializer.serialize_str(&self.0.to_string())
    }
}

#[derive(Deserialize)]
#[serde(untagged)]
enum WireRevision {
    Number(u64),
    Text(String),
}

impl<'de> Deserialize<'de> for Revision {
    fn deserialize<D: serde::Deserializer<'de>>(deserializer: D) -> Result<Self, D::Error> {
        match WireRevision::deserialize(deserializer)? {
            WireRevision::Number(value) => Ok(Self(value)),
            WireRevision::Text(text) => text
                .parse::<u64>()
                .ok()
                .filter(|value| value.to_string() == text)
                .map(Self)
                .ok_or_else(|| serde::de::Error::custom("revision is not a canonical decimal")),
        }
    }
}

impl Revision {
    #[must_use]
    pub const fn new(value: u64) -> Self {
        Self(value)
    }

    #[must_use]
    pub const fn get(self) -> u64 {
        self.0
    }
}

pub fn instant(text: &str) -> Result<Timestamp, Error> {
    text.parse::<Timestamp>()
        .ok()
        .filter(|at| at.to_string() == text)
        .ok_or(Error::InvalidInstant)
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, PartialOrd, Ord, Hash)]
pub struct Interval {
    start: Timestamp,
    end: Timestamp,
}

impl Interval {
    pub fn new(start: Timestamp, end: Timestamp) -> Result<Self, Error> {
        if start < end {
            Ok(Self { start, end })
        } else {
            Err(Error::InvalidInterval)
        }
    }

    pub fn parse(start: &str, end: &str) -> Result<Self, Error> {
        Self::new(instant(start)?, instant(end)?)
    }

    #[must_use]
    pub const fn start(&self) -> Timestamp {
        self.start
    }

    #[must_use]
    pub const fn end(&self) -> Timestamp {
        self.end
    }

    #[must_use]
    pub fn overlaps(&self, other: &Self) -> bool {
        self.start < other.end && other.start < self.end
    }
}

impl Serialize for Interval {
    fn serialize<S: serde::Serializer>(&self, serializer: S) -> Result<S::Ok, S::Error> {
        WireInterval {
            start: self.start.to_string(),
            end: self.end.to_string(),
        }
        .serialize(serializer)
    }
}

#[derive(Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
struct WireInterval {
    start: String,
    end: String,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Place {
    id: PlaceId,
    label: String,
    lat_e6: i32,
    lon_e6: i32,
}

impl Place {
    #[must_use]
    pub const fn id(&self) -> &PlaceId {
        &self.id
    }

    #[must_use]
    pub fn label(&self) -> &str {
        &self.label
    }

    #[must_use]
    pub const fn lat_e6(&self) -> i32 {
        self.lat_e6
    }

    #[must_use]
    pub const fn lon_e6(&self) -> i32 {
        self.lon_e6
    }
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Visit {
    id: VisitId,
    place: PlaceId,
    interval: Interval,
}

impl Visit {
    #[must_use]
    pub const fn id(&self) -> &VisitId {
        &self.id
    }

    #[must_use]
    pub const fn place(&self) -> &PlaceId {
        &self.place
    }

    #[must_use]
    pub const fn interval(&self) -> Interval {
        self.interval
    }

    const fn key(&self) -> (Timestamp, Timestamp, &VisitId) {
        (self.interval.start, self.interval.end, &self.id)
    }
}

#[derive(Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
struct WireVisit {
    id: VisitId,
    place: PlaceId,
    start: String,
    end: String,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Mention {
    id: MentionId,
    visit: VisitId,
}

impl Mention {
    #[must_use]
    pub const fn id(&self) -> &MentionId {
        &self.id
    }

    #[must_use]
    pub const fn visit(&self) -> &VisitId {
        &self.visit
    }
}

#[derive(Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
struct WirePlan {
    id: PlanId,
    rev: Revision,
    zone: String,
    places: Vec<Place>,
    visits: Vec<WireVisit>,
    mentions: Vec<Mention>,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Plan {
    id: PlanId,
    rev: Revision,
    zone_name: String,
    zone: TimeZone,
    places: Vec<Place>,
    visits: Vec<Visit>,
    mentions: Vec<Mention>,
}

fn unique<'a, T: Ord + 'a>(ids: impl IntoIterator<Item = &'a T>) -> Result<BTreeSet<&'a T>, Error> {
    let mut seen = BTreeSet::new();
    for id in ids {
        if !seen.insert(id) {
            return Err(Error::DuplicateId);
        }
    }
    Ok(seen)
}

impl Plan {
    pub fn from_json(text: &str) -> Result<Self, Error> {
        Self::from_wire(serde_json::from_str(text).map_err(|e| shape(&e))?)
    }

    pub fn from_value(value: Value) -> Result<Self, Error> {
        Self::from_wire(serde_json::from_value(value).map_err(|e| shape(&e))?)
    }

    fn from_wire(wire: WirePlan) -> Result<Self, Error> {
        let zone = TimeZone::get(&wire.zone).map_err(|_| Error::UnknownZone)?;
        let places = unique(wire.places.iter().map(|p| &p.id))?;
        if wire.places.iter().any(|p| {
            !(-90_000_000..=90_000_000).contains(&p.lat_e6)
                || !(-180_000_000..=180_000_000).contains(&p.lon_e6)
        }) {
            return Err(Error::InvalidCoordinate);
        }
        let visits = wire
            .visits
            .into_iter()
            .map(|v| {
                Ok(Visit {
                    interval: Interval::parse(&v.start, &v.end)?,
                    id: v.id,
                    place: v.place,
                })
            })
            .collect::<Result<Vec<_>, Error>>()?;
        if visits.iter().any(|v| !places.contains(&v.place)) {
            return Err(Error::UnknownPlace);
        }
        let visit_ids = unique(visits.iter().map(|v| &v.id))?;
        unique(wire.mentions.iter().map(|m| &m.id))?;
        if wire.mentions.iter().any(|m| !visit_ids.contains(&m.visit)) {
            return Err(Error::UnknownVisit);
        }
        Ok(Self {
            id: wire.id,
            rev: wire.rev,
            zone_name: wire.zone,
            zone,
            places: wire.places,
            visits,
            mentions: wire.mentions,
        })
    }

    #[must_use]
    pub fn to_value(&self) -> Value {
        serde_json::to_value(WirePlan {
            id: self.id.clone(),
            rev: self.rev,
            zone: self.zone_name.clone(),
            places: self.places.clone(),
            visits: self
                .visits
                .iter()
                .map(|v| WireVisit {
                    id: v.id.clone(),
                    place: v.place.clone(),
                    start: v.interval.start.to_string(),
                    end: v.interval.end.to_string(),
                })
                .collect(),
            mentions: self.mentions.clone(),
        })
        .unwrap_or(Value::Null)
    }

    #[must_use]
    pub const fn id(&self) -> &PlanId {
        &self.id
    }

    #[must_use]
    pub const fn rev(&self) -> Revision {
        self.rev
    }

    #[must_use]
    pub fn zone(&self) -> &str {
        &self.zone_name
    }

    #[must_use]
    pub fn places(&self) -> &[Place] {
        &self.places
    }

    #[must_use]
    pub fn mentions(&self) -> &[Mention] {
        &self.mentions
    }

    #[must_use]
    pub fn visits(&self) -> Vec<&Visit> {
        let mut visits: Vec<&Visit> = self.visits.iter().collect();
        visits.sort_by(|a, b| a.key().cmp(&b.key()));
        visits
    }

    #[must_use]
    pub fn visit(&self, id: &VisitId) -> Option<&Visit> {
        self.visits.iter().find(|v| &v.id == id)
    }

    #[must_use]
    pub fn place(&self, id: &PlaceId) -> Option<&Place> {
        self.places.iter().find(|p| &p.id == id)
    }

    #[must_use]
    pub fn local_date(&self, at: Timestamp) -> Date {
        at.to_zoned_datetime(self.zone.clone()).date()
    }

    #[must_use]
    pub fn local_time(&self, at: Timestamp) -> String {
        at.to_zoned_datetime(self.zone.clone())
            .strftime("%H:%M")
            .to_string()
    }

    pub fn day(&self, date: Date) -> Result<Interval, Error> {
        let start = date
            .to_zoned_datetime(self.zone.clone())
            .map_err(|_| Error::InvalidInterval)?;
        let next = date
            .tomorrow()
            .and_then(|d| d.to_zoned_datetime(self.zone.clone()))
            .map_err(|_| Error::InvalidInterval)?;
        Interval::new(start.timestamp(), next.timestamp())
    }

    pub fn days(&self) -> Result<Vec<Date>, Error> {
        let visits = self.visits();
        let (Some(first), Some(last)) = (
            visits.iter().map(|v| v.interval.start).min(),
            visits.iter().map(|v| v.interval.end).max(),
        ) else {
            return Ok(Vec::new());
        };
        let mut days = Vec::new();
        let mut date = self.local_date(first);
        while self.day(date)?.start < last {
            days.push(date);
            date = date.tomorrow().map_err(|_| Error::InvalidInterval)?;
        }
        Ok(days)
    }

    pub fn visits_on(&self, date: Date) -> Result<Vec<&Visit>, Error> {
        let day = self.day(date)?;
        Ok(self
            .visits()
            .into_iter()
            .filter(|v| v.interval.overlaps(&day))
            .collect())
    }

    pub fn resolve(&self, mention: &MentionId) -> Result<(&Visit, &Place), Error> {
        let mention = self
            .mentions
            .iter()
            .find(|m| &m.id == mention)
            .ok_or(Error::UnknownMention)?;
        let visit = self.visit(&mention.visit).ok_or(Error::UnknownVisit)?;
        let place = self.place(&visit.place).ok_or(Error::UnknownPlace)?;
        Ok((visit, place))
    }

    pub fn preview(&self, command: &Reschedule) -> Result<Preview, Error> {
        if command.plan != self.id {
            return Err(Error::PlanMismatch);
        }
        if command.base != self.rev {
            return Err(Error::StaleRevision);
        }
        let before = self
            .visit(&command.visit)
            .ok_or(Error::UnknownVisit)?
            .interval;
        let mut candidate = self.clone();
        for visit in &mut candidate.visits {
            if visit.id == command.visit {
                visit.interval = command.interval;
            }
        }
        let changes = if before == command.interval {
            Vec::new()
        } else {
            vec![Change {
                visit: command.visit.clone(),
                before,
                after: command.interval,
            }]
        };
        Ok(Preview {
            plan: self.id.clone(),
            base: self.rev,
            changes,
            candidate,
        })
    }

    pub fn review(&self, command: &Reschedule, viewer: &Availability) -> Result<Review, Error> {
        let shared = self.preview(command)?;
        let private = Private {
            before: viewer.conflicts(self.visits()),
            after: viewer.conflicts(shared.candidate.visits()),
        };
        Ok(Review { shared, private })
    }
}

#[must_use]
pub fn pins<'a>(visits: impl IntoIterator<Item = &'a Visit>) -> BTreeMap<PlaceId, Vec<VisitId>> {
    let mut sorted: Vec<&Visit> = visits.into_iter().collect();
    sorted.sort_by(|a, b| a.key().cmp(&b.key()));
    let mut pins: BTreeMap<PlaceId, Vec<VisitId>> = BTreeMap::new();
    for visit in sorted {
        pins.entry(visit.place.clone())
            .or_default()
            .push(visit.id.clone());
    }
    pins
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Reschedule {
    plan: PlanId,
    base: Revision,
    visit: VisitId,
    interval: Interval,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct WireReschedule {
    #[serde(rename = "v")]
    _version: u64,
    #[serde(rename = "op")]
    _op: String,
    plan: PlanId,
    base: Revision,
    visit: VisitId,
    start: String,
    end: String,
}

impl Reschedule {
    pub fn from_json(text: &str) -> Result<Self, Error> {
        Self::head(&serde_json::from_str(text).map_err(|e| shape(&e))?)?;
        Self::from_wire(serde_json::from_str(text).map_err(|e| shape(&e))?)
    }

    pub fn from_value(value: Value) -> Result<Self, Error> {
        Self::head(&value)?;
        Self::from_wire(serde_json::from_value(value).map_err(|e| shape(&e))?)
    }

    fn head(value: &Value) -> Result<(), Error> {
        let fields: &Map<String, Value> = value.as_object().ok_or(Error::Malformed)?;
        match fields.get("v").map(Value::as_u64) {
            None => return Err(Error::Malformed),
            Some(Some(COMMAND_VERSION)) => {}
            Some(_) => return Err(Error::UnsupportedVersion),
        }
        match fields.get("op").map(Value::as_str) {
            None => return Err(Error::Malformed),
            Some(Some("reschedule")) => {}
            Some(_) => return Err(Error::UnsupportedOperation),
        }
        Ok(())
    }

    fn from_wire(wire: WireReschedule) -> Result<Self, Error> {
        Ok(Self {
            interval: Interval::parse(&wire.start, &wire.end)?,
            plan: wire.plan,
            base: wire.base,
            visit: wire.visit,
        })
    }

    #[must_use]
    pub const fn plan(&self) -> &PlanId {
        &self.plan
    }

    #[must_use]
    pub const fn base(&self) -> Revision {
        self.base
    }

    #[must_use]
    pub const fn visit(&self) -> &VisitId {
        &self.visit
    }

    #[must_use]
    pub const fn interval(&self) -> Interval {
        self.interval
    }
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize)]
pub struct Change {
    visit: VisitId,
    before: Interval,
    after: Interval,
}

impl Change {
    #[must_use]
    pub const fn visit(&self) -> &VisitId {
        &self.visit
    }

    #[must_use]
    pub const fn before(&self) -> Interval {
        self.before
    }

    #[must_use]
    pub const fn after(&self) -> Interval {
        self.after
    }
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize)]
pub struct Preview {
    plan: PlanId,
    base: Revision,
    changes: Vec<Change>,
    #[serde(skip)]
    candidate: Plan,
}

impl Preview {
    #[must_use]
    pub fn changes(&self) -> &[Change] {
        &self.changes
    }

    #[must_use]
    pub const fn candidate(&self) -> &Plan {
        &self.candidate
    }

    #[must_use]
    pub fn to_value(&self) -> Value {
        let mut value = serde_json::to_value(self).unwrap_or(Value::Null);
        if let Some(fields) = value.as_object_mut() {
            fields.insert("candidate".to_owned(), self.candidate.to_value());
        }
        value
    }
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Availability {
    busy: Vec<Interval>,
    fresh: bool,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct WireAvailability {
    busy: Vec<WireInterval>,
    fresh: bool,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub enum Overlap {
    Unknown,
    Known(Vec<VisitId>),
}

impl Availability {
    pub fn from_json(text: &str) -> Result<Self, Error> {
        Self::from_wire(&serde_json::from_str(text).map_err(|e| shape(&e))?)
    }

    pub fn from_value(value: Value) -> Result<Self, Error> {
        Self::from_wire(&serde_json::from_value(value).map_err(|e| shape(&e))?)
    }

    fn from_wire(wire: &WireAvailability) -> Result<Self, Error> {
        Ok(Self {
            busy: wire
                .busy
                .iter()
                .map(|b| Interval::parse(&b.start, &b.end))
                .collect::<Result<_, _>>()?,
            fresh: wire.fresh,
        })
    }

    #[must_use]
    pub fn conflicts<'a>(&self, visits: impl IntoIterator<Item = &'a Visit>) -> Overlap {
        if !self.fresh {
            return Overlap::Unknown;
        }
        let mut sorted: Vec<&Visit> = visits.into_iter().collect();
        sorted.sort_by(|a, b| a.key().cmp(&b.key()));
        Overlap::Known(
            sorted
                .into_iter()
                .filter(|v| self.busy.iter().any(|b| b.overlaps(&v.interval)))
                .map(|v| v.id.clone())
                .collect(),
        )
    }
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Private {
    before: Overlap,
    after: Overlap,
}

impl Private {
    #[must_use]
    pub const fn before(&self) -> &Overlap {
        &self.before
    }

    #[must_use]
    pub const fn after(&self) -> &Overlap {
        &self.after
    }
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Review {
    shared: Preview,
    private: Private,
}

impl Review {
    #[must_use]
    pub const fn shared(&self) -> &Preview {
        &self.shared
    }

    #[must_use]
    pub const fn private(&self) -> &Private {
        &self.private
    }
}
