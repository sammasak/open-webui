#![expect(
    clippy::unwrap_used,
    clippy::indexing_slicing,
    reason = "test helpers fail the test on a broken fixture"
)]

use planner_core::{BUILD, Error, Plan, Reschedule, call, instant};
use serde_json::{Value, json};

const FIXTURE: &str = include_str!("fixtures/move-visit.json");

fn fixture() -> Value {
    serde_json::from_str(FIXTURE).unwrap()
}

fn ask(request: &Value) -> Value {
    serde_json::from_str(&call(&request.to_string())).unwrap()
}

fn review(viewer: &str) -> Value {
    let f = fixture();
    ask(&json!({
        "protocol": 1, "op": "review", "plan": f["plan"],
        "command": f["proposal"], "viewer": f["privateHarnessOnly"][viewer]
    }))
}

fn code(reply: &Value) -> &str {
    assert_eq!(reply["ok"], json!(false));
    reply["error"]["code"].as_str().unwrap()
}

#[test]
fn identity_names_build_protocol_command_and_codes() {
    let reply = ask(&json!({"protocol": 1, "op": "identity"}));
    assert_eq!(reply["ok"], json!(true));
    assert_eq!(reply["build"], json!(BUILD));
    assert_eq!(reply["protocol"], json!(1));
    assert_eq!(reply["command"], json!(1));
    let codes: Vec<&str> = Error::ALL.iter().map(|e| e.code()).collect();
    assert_eq!(reply["codes"], json!(codes));
}

#[test]
fn project_and_review_match_the_fixture() {
    let f = fixture();
    let expect = &f["expect"];
    let before = ask(&json!({"protocol": 1, "op": "project", "plan": f["plan"], "day": f["day"]}));
    assert_eq!(before["visits"], expect["dayVisitIds"]);
    assert_eq!(before["dayPins"], expect["pinsByPlaceForDay"]);
    assert_eq!(before["tripPins"], expect["pinsByPlaceForTrip"]);
    assert_eq!(before["starts"], expect["beforeLocalStartsForDay"]);
    assert_eq!(
        before["days"],
        json!(["2027-03-27", "2027-03-28", "2027-03-29"])
    );
    for viewer in ["A", "B"] {
        let reply = review(viewer);
        assert_eq!(reply["ok"], json!(true));
        let conflicts = |when: &str, key: &str| {
            assert_eq!(reply["private"][when]["known"], json!(true));
            assert_eq!(reply["private"][when]["visits"], expect[key][viewer]);
        };
        conflicts("before", "conflictsBefore");
        conflicts("after", "conflictsAfter");
        let after = ask(&json!({
            "protocol": 1, "op": "project",
            "plan": reply["shared"]["candidate"], "day": f["day"]
        }));
        assert_eq!(after["starts"], expect["afterLocalStartsForDay"]);
    }
    assert_eq!(review("A")["shared"], review("B")["shared"]);
}

#[test]
fn revalidation_errors_cross_the_protocol() {
    let f = fixture();
    let errors = &f["expect"]["revalidationErrors"];
    let mut plan = f["plan"].clone();
    plan["rev"] = json!(8);
    let stale = ask(&json!({
        "protocol": 1, "op": "review", "plan": plan,
        "command": f["proposal"], "viewer": f["privateHarnessOnly"]["A"]
    }));
    assert_eq!(code(&stale), errors["baseChanged"]);
    let mut extra = f["proposal"].clone();
    extra["note"] = json!("x");
    let reply = ask(&json!({
        "protocol": 1, "op": "review", "plan": f["plan"],
        "command": extra, "viewer": f["privateHarnessOnly"]["A"]
    }));
    assert_eq!(code(&reply), errors["extraField"]);
    let mut backwards = f["proposal"].clone();
    backwards["end"] = backwards["start"].clone();
    let reply = ask(&json!({
        "protocol": 1, "op": "review", "plan": f["plan"],
        "command": backwards, "viewer": f["privateHarnessOnly"]["A"]
    }));
    assert_eq!(code(&reply), errors["invalidInterval"]);
}

#[test]
fn protocol_refuses_bad_envelopes() {
    assert_eq!(
        code(&ask(&json!({"protocol": 2, "op": "identity"}))),
        "unsupported_version"
    );
    assert_eq!(
        code(&ask(&json!({"protocol": 1, "op": "commit"}))),
        "unsupported_operation"
    );
    assert_eq!(
        code(&ask(&json!({"protocol": 1, "op": "identity", "x": 1}))),
        "unknown_field"
    );
    assert_eq!(
        code(&ask(
            &json!({"protocol": 1, "op": "identity", "day": "2027-03-28"})
        )),
        "unknown_field"
    );
    assert_eq!(
        code(&ask(&json!({"protocol": 1, "op": "review"}))),
        "malformed"
    );
    let f = fixture();
    let project_with_viewer = json!({
        "protocol": 1, "op": "project", "plan": f["plan"], "day": f["day"],
        "viewer": f["privateHarnessOnly"]["A"]
    });
    assert_eq!(code(&ask(&project_with_viewer)), "unknown_field");
    let reply: Value = serde_json::from_str(&call("not json")).unwrap();
    assert_eq!(code(&reply), "malformed");
    assert_eq!(reply["build"], json!(BUILD));
}

#[test]
fn revisions_beyond_two_to_the_53_survive_as_strings() {
    let f = fixture();
    let big = "18446744073709551615";
    let mut plan = f["plan"].clone();
    plan["rev"] = json!(big);
    let mut command = f["proposal"].clone();
    command["base"] = json!(big);
    let reply = ask(&json!({
        "protocol": 1, "op": "review", "plan": plan,
        "command": command, "viewer": f["privateHarnessOnly"]["B"]
    }));
    assert_eq!(reply["shared"]["base"], json!(big));
    assert_eq!(reply["shared"]["candidate"]["rev"], json!(big));
    let nanos = "1798761600123456789";
    plan["rev"] = json!(nanos);
    command["base"] = json!(nanos);
    let reply = ask(&json!({
        "protocol": 1, "op": "review", "plan": plan,
        "command": command, "viewer": f["privateHarnessOnly"]["B"]
    }));
    assert_eq!(reply["shared"]["base"], json!(nanos));
    for bad in ["007", "", "-1", "1e3", "18446744073709551616"] {
        let mut plan = f["plan"].clone();
        plan["rev"] = json!(bad);
        assert_eq!(
            Plan::from_value(plan).unwrap_err(),
            Error::Malformed,
            "{bad}"
        );
    }
}

#[test]
fn instants_must_be_canonical_utc() {
    assert!(instant("2027-03-28T09:00:00Z").is_ok());
    for bad in [
        "2027-03-28 09:00:00Z",
        "20270328T090000Z",
        "2027-03-28T09:00Z",
        "2027-03-28T09:00:60Z",
        "2027-03-28T09:00:00z",
        "2027-03-28T11:00:00+02:00",
        "2027-03-28T09:00:00.000Z",
    ] {
        assert_eq!(instant(bad).unwrap_err(), Error::InvalidInstant, "{bad}");
    }
}

#[test]
fn a_repeated_key_is_malformed_in_every_input() {
    let command = r#"{"v":1,"op":"reschedule","plan":"p1","base":7,"base":8,"visit":"v1","start":"2027-03-28T12:00:00Z","end":"2027-03-28T13:00:00Z"}"#;
    assert_eq!(
        Reschedule::from_json(command).unwrap_err(),
        Error::Malformed
    );
    let f = fixture();
    let plan = f["plan"].to_string();
    let doubled = plan.replacen("\"rev\":7", "\"rev\":7,\"rev\":8", 1);
    assert_ne!(plan, doubled);
    assert_eq!(Plan::from_json(&doubled).unwrap_err(), Error::Malformed);
    let request = format!(
        r#"{{"protocol":1,"op":"review","plan":{plan},"command":{command},"viewer":{}}}"#,
        f["privateHarnessOnly"]["A"]
    );
    assert_eq!(
        code(&serde_json::from_str(&call(&request)).unwrap()),
        "malformed"
    );
    let twice = r#"{"protocol":1,"protocol":1,"op":"identity"}"#;
    assert_eq!(
        code(&serde_json::from_str(&call(twice)).unwrap()),
        "malformed"
    );
}

#[test]
fn validate_returns_the_canonical_plan_and_refuses_extras() {
    let f = fixture();
    let reply = ask(&json!({"protocol": 1, "op": "validate", "plan": f["plan"]}));
    assert_eq!(reply["ok"], json!(true));
    let mut expected = f["plan"].clone();
    expected["rev"] = json!("7");
    assert_eq!(reply["plan"], expected);
    let mut bad = f["plan"].clone();
    bad["visits"][0]["busy"] = json!([]);
    assert_eq!(
        code(&ask(&json!({"protocol": 1, "op": "validate", "plan": bad}))),
        "unknown_field"
    );
    let with_day = json!({"protocol": 1, "op": "validate", "plan": f["plan"], "day": f["day"]});
    assert_eq!(code(&ask(&with_day)), "unknown_field");
}
