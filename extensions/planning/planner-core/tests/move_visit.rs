#![expect(
    clippy::unwrap_used,
    clippy::indexing_slicing,
    clippy::panic,
    reason = "test helpers fail the test on a broken fixture"
)]

use std::collections::BTreeMap;

use jiff::civil::Date;
use planner_core::{
    Availability, COMMAND_VERSION, Error, Interval, MentionId, Overlap, Plan, Reschedule, VisitId,
    instant, pins,
};
use serde_json::{Value, json};

const FIXTURE: &str = include_str!("fixtures/move-visit.json");

fn fixture() -> Value {
    serde_json::from_str(FIXTURE).unwrap()
}

fn plan() -> Plan {
    Plan::from_value(fixture()["plan"].clone()).unwrap()
}

fn proposal() -> Value {
    fixture()["proposal"].clone()
}

fn command() -> Reschedule {
    Reschedule::from_value(proposal()).unwrap()
}

fn viewer(name: &str) -> Availability {
    Availability::from_value(fixture()["privateHarnessOnly"][name].clone()).unwrap()
}

fn day() -> Date {
    fixture()["day"].as_str().unwrap().parse().unwrap()
}

fn ids(visits: &[&planner_core::Visit]) -> Vec<String> {
    visits.iter().map(|v| v.id().as_str().to_owned()).collect()
}

fn expected_ids(value: &Value) -> Vec<String> {
    value
        .as_array()
        .unwrap()
        .iter()
        .map(|v| v.as_str().unwrap().to_owned())
        .collect()
}

fn pin_map(pins: BTreeMap<planner_core::PlaceId, Vec<VisitId>>) -> Value {
    Value::Object(
        pins.into_iter()
            .map(|(place, visits)| {
                (
                    place.as_str().to_owned(),
                    visits.iter().map(|v| json!(v.as_str())).collect(),
                )
            })
            .collect(),
    )
}

fn known(overlap: &Overlap) -> Vec<String> {
    match overlap {
        Overlap::Known(ids) => ids.iter().map(|v| v.as_str().to_owned()).collect(),
        Overlap::Unknown => panic!("expected a known overlap"),
    }
}

fn local_starts(plan: &Plan, date: Date) -> Value {
    plan.visits_on(date)
        .unwrap()
        .iter()
        .map(|v| json!(plan.local_time(v.interval().start())))
        .collect()
}

fn with_proposal(edit: impl FnOnce(&mut serde_json::Map<String, Value>)) -> Value {
    let mut value = proposal();
    edit(value.as_object_mut().unwrap());
    value
}

fn zoned(zone: &str, visits: &Value) -> Plan {
    Plan::from_value(json!({
        "id": "z", "rev": 1, "zone": zone,
        "places": [{"id": "x", "label": "X", "lat_e6": 0, "lon_e6": 0}],
        "visits": visits,
        "mentions": []
    }))
    .unwrap()
}

#[test]
fn spring_trip_has_three_days_three_places_four_visits() {
    let plan = plan();
    let days: Vec<String> = plan
        .days()
        .unwrap()
        .iter()
        .map(ToString::to_string)
        .collect();
    assert_eq!(days, ["2027-03-27", "2027-03-28", "2027-03-29"]);
    assert_eq!(plan.places().len(), 3);
    assert_eq!(plan.visits().len(), 4);
    assert_eq!(plan.zone(), "Europe/Madrid");
    let sunday = plan.day(day()).unwrap();
    assert_eq!(sunday.start(), instant("2027-03-27T23:00:00Z").unwrap());
    assert_eq!(sunday.end(), instant("2027-03-28T22:00:00Z").unwrap());
}

#[test]
fn day_and_trip_projection_match_the_fixture() {
    let plan = plan();
    let expect = &fixture()["expect"];
    let on_day = plan.visits_on(day()).unwrap();
    assert_eq!(ids(&on_day), expected_ids(&expect["dayVisitIds"]));
    assert_eq!(
        pin_map(pins(on_day.iter().copied())),
        expect["pinsByPlaceForDay"]
    );
    assert_eq!(pin_map(pins(plan.visits())), expect["pinsByPlaceForTrip"]);
    assert_eq!(
        local_starts(&plan, day()),
        expect["beforeLocalStartsForDay"]
    );
}

#[test]
fn sunday_has_one_pin_with_two_visits() {
    let plan = plan();
    let sunday = pins(plan.visits_on(day()).unwrap());
    assert_eq!(sunday.len(), 1);
    assert_eq!(sunday.values().next().unwrap().len(), 2);
}

#[test]
fn mentions_resolve_to_visits_and_their_place() {
    let plan = plan();
    for (mention, visit) in [("m1", "v1"), ("m2", "v2")] {
        let (v, place) = plan.resolve(&MentionId::new(mention)).unwrap();
        assert_eq!(v.id().as_str(), visit);
        assert_eq!(place.id().as_str(), "s");
        assert_eq!(place.label(), "Square");
    }
    assert_eq!(
        plan.resolve(&MentionId::new("m9")).unwrap_err(),
        Error::UnknownMention
    );
}

#[test]
fn preview_moves_only_v1_and_keeps_the_base_snapshot() {
    let plan = plan();
    let snapshot = plan.to_value();
    let mut original = fixture()["plan"].clone();
    original["rev"] = json!("7");
    assert_eq!(snapshot, original);
    let expect = &fixture()["expect"];
    let preview = plan.preview(&command()).unwrap();
    let candidate = preview.candidate();

    assert_eq!(
        local_starts(candidate, day()),
        expect["afterLocalStartsForDay"]
    );
    assert_eq!(preview.changes().len(), 1);
    let change = &preview.changes()[0];
    assert_eq!(change.visit().as_str(), "v1");
    assert_eq!(plan.local_time(change.before().start()), "11:00");
    assert_eq!(plan.local_time(change.after().start()), "14:00");

    for id in expected_ids(&expect["unchangedVisits"]) {
        let id = VisitId::new(id);
        assert_eq!(candidate.visit(&id), plan.visit(&id));
    }
    assert_eq!(candidate.mentions(), plan.mentions());
    assert_eq!(candidate.places(), plan.places());
    assert_eq!(candidate.rev(), plan.rev());
    assert_eq!(plan.to_value(), snapshot);
    assert_eq!(Plan::from_value(snapshot).unwrap(), plan);
}

#[test]
fn private_conflict_is_only_for_a_before_the_move() {
    let plan = plan();
    let expect = &fixture()["expect"];
    for name in ["A", "B"] {
        let review = plan.review(&command(), &viewer(name)).unwrap();
        assert_eq!(
            known(review.private().before()),
            expected_ids(&expect["conflictsBefore"][name])
        );
        assert_eq!(
            known(review.private().after()),
            expected_ids(&expect["conflictsAfter"][name])
        );
    }
}

#[test]
fn shared_diff_is_identical_for_both_viewers_and_carries_no_private_values() {
    let plan = plan();
    let a = plan.review(&command(), &viewer("A")).unwrap();
    let b = plan.review(&command(), &viewer("B")).unwrap();
    assert_eq!(a.shared(), b.shared());
    let shared = a.shared().to_value().to_string();
    assert_eq!(shared, b.shared().to_value().to_string());
    for busy in fixture()["privateHarnessOnly"]["A"]["busy"]
        .as_array()
        .unwrap()
    {
        for edge in ["start", "end"] {
            assert!(!shared.contains(busy[edge].as_str().unwrap()));
        }
    }
    assert!(!shared.contains("busy"));
    assert!(!shared.contains("fresh"));
}

#[test]
fn touching_intervals_do_not_clash() {
    let plan = plan();
    let touching = Availability::from_value(json!({
        "busy": [
            {"start": "2027-03-28T08:00:00Z", "end": "2027-03-28T09:00:00Z"},
            {"start": "2027-03-28T10:00:00Z", "end": "2027-03-28T11:00:00Z"}
        ],
        "fresh": true
    }))
    .unwrap();
    assert_eq!(touching.conflicts(plan.visits()), Overlap::Known(vec![]));
    let one_second = Availability::from_value(json!({
        "busy": [{"start": "2027-03-28T08:00:00Z", "end": "2027-03-28T09:00:01Z"}],
        "fresh": true
    }))
    .unwrap();
    assert_eq!(
        one_second.conflicts(plan.visits()),
        Overlap::Known(vec![VisitId::new("v1")])
    );
}

#[test]
fn stale_availability_stays_unknown() {
    let stale = Availability::from_value(json!({
        "busy": [{"start": "2027-03-28T08:30:00Z", "end": "2027-03-28T09:45:00Z"}],
        "fresh": false
    }))
    .unwrap();
    let review = plan().review(&command(), &stale).unwrap();
    assert_eq!(review.private().before(), &Overlap::Unknown);
    assert_eq!(review.private().after(), &Overlap::Unknown);
}

#[test]
fn madrid_autumn_change_has_a_25_hour_day() {
    let plan = zoned(
        "Europe/Madrid",
        &json!([
            {"id": "a", "place": "x", "start": "2027-10-30T22:30:00Z", "end": "2027-10-30T23:00:00Z"},
            {"id": "b", "place": "x", "start": "2027-10-31T00:59:59Z", "end": "2027-10-31T01:00:00Z"},
            {"id": "c", "place": "x", "start": "2027-10-31T01:00:00Z", "end": "2027-10-31T02:00:00Z"}
        ]),
    );
    let date: Date = "2027-10-31".parse().unwrap();
    let span = plan.day(date).unwrap();
    assert_eq!(span.start(), instant("2027-10-30T22:00:00Z").unwrap());
    assert_eq!(span.end(), instant("2027-10-31T23:00:00Z").unwrap());
    assert_eq!(
        local_starts(&plan, date),
        json!(["00:30", "02:59", "02:00"])
    );
    assert_eq!(
        ids(&plan.visits_on("2027-10-30".parse().unwrap()).unwrap()),
        Vec::<String>::new()
    );
}

#[test]
fn stockholm_spring_change_skips_an_hour() {
    let plan = zoned(
        "Europe/Stockholm",
        &json!([
            {"id": "a", "place": "x", "start": "2027-03-28T00:59:59Z", "end": "2027-03-28T01:00:00Z"},
            {"id": "b", "place": "x", "start": "2027-03-28T01:00:00Z", "end": "2027-03-28T02:00:00Z"}
        ]),
    );
    let date: Date = "2027-03-28".parse().unwrap();
    let span = plan.day(date).unwrap();
    assert_eq!(span.start(), instant("2027-03-27T23:00:00Z").unwrap());
    assert_eq!(span.end(), instant("2027-03-28T22:00:00Z").unwrap());
    assert_eq!(local_starts(&plan, date), json!(["01:59", "03:00"]));
}

#[test]
fn stockholm_autumn_change_repeats_an_hour() {
    let plan = zoned(
        "Europe/Stockholm",
        &json!([
            {"id": "a", "place": "x", "start": "2027-10-31T00:30:00Z", "end": "2027-10-31T00:45:00Z"},
            {"id": "b", "place": "x", "start": "2027-10-31T01:30:00Z", "end": "2027-10-31T01:45:00Z"},
            {"id": "c", "place": "x", "start": "2027-10-31T22:59:59Z", "end": "2027-10-31T23:00:00Z"},
            {"id": "d", "place": "x", "start": "2027-10-31T23:00:00Z", "end": "2027-10-31T23:30:00Z"}
        ]),
    );
    let date: Date = "2027-10-31".parse().unwrap();
    assert_eq!(
        local_starts(&plan, date),
        json!(["02:30", "02:30", "23:59"])
    );
    let next = plan.visits_on("2027-11-01".parse().unwrap()).unwrap();
    assert_eq!(ids(&next), ["d"]);
}

#[test]
fn ordering_is_deterministic_for_equal_starts() {
    let plan = zoned(
        "Europe/Stockholm",
        &json!([
            {"id": "q", "place": "x", "start": "2027-05-01T10:00:00Z", "end": "2027-05-01T12:00:00Z"},
            {"id": "p", "place": "x", "start": "2027-05-01T10:00:00Z", "end": "2027-05-01T12:00:00Z"},
            {"id": "r", "place": "x", "start": "2027-05-01T10:00:00Z", "end": "2027-05-01T11:00:00Z"}
        ]),
    );
    assert_eq!(ids(&plan.visits()), ["r", "p", "q"]);
}

#[test]
fn revalidation_errors_match_the_fixture() {
    let errors = &fixture()["expect"]["revalidationErrors"];
    let mut moved = fixture()["plan"].clone();
    moved["rev"] = json!(8);
    let moved = Plan::from_value(moved).unwrap();
    assert_eq!(
        moved.preview(&command()).unwrap_err().code(),
        errors["baseChanged"]
    );

    let extra = with_proposal(|p| {
        p.insert("note".into(), json!("x"));
    });
    assert_eq!(
        Reschedule::from_value(extra).unwrap_err().code(),
        errors["extraField"]
    );

    let backwards = with_proposal(|p| {
        p.insert("end".into(), json!("2027-03-28T11:00:00Z"));
    });
    assert_eq!(
        Reschedule::from_value(backwards).unwrap_err().code(),
        errors["invalidInterval"]
    );
    let empty = with_proposal(|p| {
        p.insert("end".into(), json!("2027-03-28T12:00:00Z"));
    });
    assert_eq!(
        Reschedule::from_value(empty).unwrap_err(),
        Error::InvalidInterval
    );
}

#[test]
fn unknown_visit_and_mismatched_plan_are_rejected() {
    let plan = plan();
    let ghost = Reschedule::from_value(with_proposal(|p| {
        p.insert("visit".into(), json!("v9"));
    }))
    .unwrap();
    assert_eq!(plan.preview(&ghost).unwrap_err().code(), "unknown_visit");
    let other = Reschedule::from_value(with_proposal(|p| {
        p.insert("plan".into(), json!("p2"));
    }))
    .unwrap();
    assert_eq!(plan.preview(&other).unwrap_err().code(), "plan_mismatch");
    let snapshot = plan.to_value();
    assert_eq!(plan.to_value(), snapshot);
}

#[test]
fn unsupported_versions_operations_and_fields_are_rejected() {
    let v2 = with_proposal(|p| {
        p.insert("v".into(), json!(2));
    });
    assert_eq!(
        Reschedule::from_value(v2).unwrap_err(),
        Error::UnsupportedVersion
    );
    let op = with_proposal(|p| {
        p.insert("op".into(), json!("delete"));
    });
    assert_eq!(
        Reschedule::from_value(op).unwrap_err(),
        Error::UnsupportedOperation
    );
    let missing = with_proposal(|p| {
        p.remove("v");
    });
    assert_eq!(
        Reschedule::from_value(missing).unwrap_err(),
        Error::Malformed
    );
    let offset = with_proposal(|p| {
        p.insert("start".into(), json!("2027-03-28T14:00:00+02:00"));
    });
    assert_eq!(
        Reschedule::from_value(offset).unwrap_err(),
        Error::InvalidInstant
    );
    let private = with_proposal(|p| {
        p.insert("busy".into(), json!([]));
    });
    assert_eq!(
        Reschedule::from_value(private).unwrap_err(),
        Error::UnknownField
    );

    let mut plan = fixture()["plan"].clone();
    plan["visits"][0]["owner"] = json!("a");
    assert_eq!(Plan::from_value(plan).unwrap_err(), Error::UnknownField);
    let mut plan = fixture()["plan"].clone();
    plan["zone"] = json!("Mars/Olympus");
    assert_eq!(Plan::from_value(plan).unwrap_err(), Error::UnknownZone);
    let mut plan = fixture()["plan"].clone();
    plan["visits"][1]["id"] = json!("v0");
    assert_eq!(Plan::from_value(plan).unwrap_err(), Error::DuplicateId);
    let mut plan = fixture()["plan"].clone();
    plan["visits"][1]["place"] = json!("nowhere");
    assert_eq!(Plan::from_value(plan).unwrap_err(), Error::UnknownPlace);
    let mut plan = fixture()["plan"].clone();
    plan["mentions"][0]["visit"] = json!("v9");
    assert_eq!(Plan::from_value(plan).unwrap_err(), Error::UnknownVisit);
    let mut plan = fixture()["plan"].clone();
    plan["places"][0]["lat_e6"] = json!(91_000_000);
    assert_eq!(
        Plan::from_value(plan).unwrap_err(),
        Error::InvalidCoordinate
    );
}

#[test]
fn same_place_supports_two_visits_and_two_plans_keep_their_ids() {
    let plan = plan();
    assert_eq!(
        plan.visits()
            .into_iter()
            .filter(|v| v.place().as_str() == "s")
            .count(),
        2
    );
    let mut twin = fixture()["plan"].clone();
    twin["id"] = json!("p2");
    let twin = Plan::from_value(twin).unwrap();
    assert_eq!(twin.preview(&command()).unwrap_err(), Error::PlanMismatch);
    assert!(plan.preview(&command()).is_ok());
}

#[test]
fn error_vocabulary_and_version_are_pinned() {
    let codes: Vec<&str> = Error::ALL.iter().map(|e| e.code()).collect();
    assert_eq!(
        codes,
        [
            "stale_revision",
            "invalid_interval",
            "unknown_field",
            "unknown_visit",
            "unknown_place",
            "unknown_mention",
            "plan_mismatch",
            "unsupported_version",
            "unsupported_operation",
            "invalid_instant",
            "invalid_coordinate",
            "unknown_zone",
            "duplicate_id",
            "malformed",
        ]
    );
    for error in Error::ALL {
        assert_eq!(error.to_string(), error.code());
    }
    assert_eq!(COMMAND_VERSION, 1);
    assert_eq!(fixture()["proposal"]["v"], json!(COMMAND_VERSION));
}

#[test]
fn intervals_are_half_open_and_ordered() {
    let a = Interval::parse("2027-03-28T09:00:00Z", "2027-03-28T10:00:00Z").unwrap();
    let b = Interval::parse("2027-03-28T10:00:00Z", "2027-03-28T11:00:00Z").unwrap();
    assert!(!a.overlaps(&b));
    assert!(!b.overlaps(&a));
    assert!(a.overlaps(&a));
    assert_eq!(
        Interval::parse("2027-03-28T10:00:00Z", "2027-03-28T10:00:00Z").unwrap_err(),
        Error::InvalidInterval
    );
}
