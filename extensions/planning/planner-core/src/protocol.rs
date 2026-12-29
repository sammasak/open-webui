use serde::Deserialize;
use serde_json::value::RawValue;
use serde_json::{Value, json};

use crate::{Availability, COMMAND_VERSION, Error, Overlap, Plan, Reschedule, pins};

pub const PROTOCOL_VERSION: u64 = 1;

pub const BUILD: &str = match option_env!("PLANNER_BUILD") {
    Some(build) => build,
    None => "dev",
};

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Request<'a> {
    protocol: u64,
    op: String,
    #[serde(borrow)]
    plan: Option<&'a RawValue>,
    #[serde(borrow)]
    command: Option<&'a RawValue>,
    #[serde(borrow)]
    viewer: Option<&'a RawValue>,
    day: Option<String>,
}

fn overlap(overlap: &Overlap) -> Value {
    match overlap {
        Overlap::Unknown => json!({"known": false}),
        Overlap::Known(visits) => json!({"known": true, "visits": visits}),
    }
}

fn project(plan: &Plan, day: &str) -> Result<Value, Error> {
    let date = day.parse().map_err(|_| Error::Malformed)?;
    let on_day = plan.visits_on(date)?;
    let days: Vec<String> = plan.days()?.iter().map(ToString::to_string).collect();
    let starts: Vec<String> = on_day
        .iter()
        .map(|v| plan.local_time(v.interval().start()))
        .collect();
    let visits: Vec<&str> = on_day.iter().map(|v| v.id().as_str()).collect();
    Ok(json!({
        "days": days,
        "visits": visits,
        "starts": starts,
        "dayPins": pins(on_day.iter().copied()),
        "tripPins": pins(plan.visits()),
    }))
}

fn part(raw: Option<&RawValue>) -> Result<&str, Error> {
    raw.map(RawValue::get).ok_or(Error::Malformed)
}

fn answer(request: &Request<'_>) -> Result<Value, Error> {
    if request.protocol != PROTOCOL_VERSION {
        return Err(Error::UnsupportedVersion);
    }
    match request.op.as_str() {
        "identity" => {
            if request.plan.is_some()
                || request.command.is_some()
                || request.viewer.is_some()
                || request.day.is_some()
            {
                return Err(Error::UnknownField);
            }
            let codes: Vec<&str> = Error::ALL.iter().map(|e| e.code()).collect();
            Ok(json!({"command": COMMAND_VERSION, "codes": codes}))
        }
        "validate" => {
            if request.command.is_some() || request.viewer.is_some() || request.day.is_some() {
                return Err(Error::UnknownField);
            }
            Ok(json!({"plan": Plan::from_json(part(request.plan)?)?.to_value()}))
        }
        "project" => {
            if request.command.is_some() || request.viewer.is_some() {
                return Err(Error::UnknownField);
            }
            let plan = Plan::from_json(part(request.plan)?)?;
            project(&plan, request.day.as_deref().ok_or(Error::Malformed)?)
        }
        "review" => {
            if request.day.is_some() {
                return Err(Error::UnknownField);
            }
            let plan = Plan::from_json(part(request.plan)?)?;
            let command = Reschedule::from_json(part(request.command)?)?;
            let viewer = Availability::from_json(part(request.viewer)?)?;
            let review = plan.review(&command, &viewer)?;
            Ok(json!({
                "shared": review.shared().to_value(),
                "private": {
                    "before": overlap(review.private().before()),
                    "after": overlap(review.private().after()),
                },
            }))
        }
        _ => Err(Error::UnsupportedOperation),
    }
}

#[must_use]
pub fn call(request: &str) -> String {
    let result = serde_json::from_str::<Request<'_>>(request)
        .map_err(|e| crate::shape(&e))
        .and_then(|request| answer(&request));
    let mut reply = match result {
        Ok(Value::Object(fields)) => fields,
        Ok(_) => serde_json::Map::new(),
        Err(error) => {
            let mut fields = serde_json::Map::new();
            fields.insert("error".to_owned(), json!({"code": error.code()}));
            fields
        }
    };
    let ok = !reply.contains_key("error");
    reply.insert("ok".to_owned(), json!(ok));
    reply.insert("protocol".to_owned(), json!(PROTOCOL_VERSION));
    reply.insert("build".to_owned(), json!(BUILD));
    Value::Object(reply).to_string()
}
