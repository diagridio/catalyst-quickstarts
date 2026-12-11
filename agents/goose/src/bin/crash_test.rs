//! Crash Recovery Test: proves a Goose conversation survives its process being
//! killed mid-turn. This is the whole point of running Goose on Dapr Workflows
//! via Diagrid, so it is worth demonstrating rather than taking on faith.
//!
//! Start it with:
//!
//!   diagrid dev run -f dev-crash-test.yaml --approve
//!
//! It serves the same crash-demo contract as every other agent quickstart in
//! this repo, on APP_PORT (default 8001):
//!
//!   GET  /            health check, answers once the workflow worker has started
//!   POST /crash/run   { id, prompt, kill_after_seconds? } runs one release under
//!                     the workflow instance ID you choose and waits for it.
//!                     The id may contain only letters, digits, '-' and '_'.
//!   POST /crash/kill  kills this process outright, like a real crash
//!
//! One release is three Goose turns in one Goose session, each its own
//! checkpointed Dapr activity:
//!
//!   1. Goose writes the release notes (your prompt).
//!   2. Goose runs the release checks, a shell command that deliberately takes
//!      CRASH_DELAY_SECONDS. This is the window the crash lands in.
//!   3. Goose adds the check results to the release notes.
//!
//! Restart with the same command after the crash and Diagrid hands the run
//! back: the interrupted turn 2 runs again in a fresh Goose process that
//! reloads the same Goose session, then turn 3 runs. Turn 1 does not, and that
//! absence is the proof that its recorded result was replayed from Diagrid's
//! workflow history instead of being paid for twice. See README.md for the full
//! walkthrough.

use std::collections::HashMap;
use std::sync::{Arc, Mutex};
use std::time::Duration;

use axum::extract::{Request, State};
use axum::http::StatusCode;
use axum::middleware::{self, Next};
use axum::response::{IntoResponse, Response};
use axum::routing::{get, post};
use axum::{Json, Router};
use dapr::workflow::{
    ActivityContext, FetchOptions, RegistryExt, RuntimeStatus, ScheduleOptions, WorkflowError,
    WorkflowSchedulingClient,
};
use diagrid_goose::{
    GooseWorkflowOutput, RunTurnInput, RunTurnOutput, ACTIVITY_NAME, WORKFLOW_NAME,
};
use goose_release_manager::goose::{self, Goose};
use serde_json::{json, Value};

/// Turn 2's message. `{delay}` is CRASH_DELAY_SECONDS when the run is
/// scheduled; it is part of the durable input, so a restart with another value
/// does not change a run that already exists.
const CHECKS_TASK: &str = "Run the release checks: use your shell tool to run \
     `sleep {delay} && echo \"All release checks passed\"`, wait for it to finish, \
     then reply with its output.";
/// Turn 3's message.
const UPDATE_TASK: &str = "Add a \"Release checks\" section to the release notes \
     with the result of the checks you just ran, then reply with the file's full contents.";

/// Self-kills asked for by kill_after_seconds, keyed by workflow instance ID.
///
/// Recorded by POST /crash/run only when it schedules a NEW run, and acted on by
/// turn 2 of that run. Process memory on purpose: the process that restarts
/// after the crash starts with nothing armed, so the resumed turn 2 does not
/// kill it a second time, and a request that attaches to an existing run never
/// arms anything.
static ARMED: Mutex<Option<HashMap<String, u64>>> = Mutex::new(None);

fn arm(id: &str, seconds: u64) {
    ARMED
        .lock()
        .unwrap()
        .get_or_insert_with(HashMap::new)
        .insert(id.to_string(), seconds);
}

/// Read AND clear, so one recorded request arms exactly one turn 2.
fn take_armed(id: &str) -> Option<u64> {
    ARMED
        .lock()
        .unwrap()
        .as_mut()
        .and_then(|armed| armed.remove(id))
}

fn env_u64(name: &str, default: u64) -> u64 {
    std::env::var(name)
        .ok()
        .and_then(|value| value.trim().parse().ok())
        .unwrap_or(default)
}

/// Print one line and exit with code 1, with no graceful shutdown: the
/// activity in flight never completes, so Diagrid has to recover the run
/// rather than retry a failure. Rust's stdout is line-buffered, so the line is
/// written before the exit.
fn hard_exit(line: &str) -> ! {
    println!("{line}");
    std::process::exit(1);
}

/// The seconds in turn 2's `sleep N`, read back out of its durable message.
fn delay_in(task: &str) -> u64 {
    task.split("sleep ")
        .nth(1)
        .and_then(|rest| rest.split_whitespace().next())
        .and_then(|n| n.parse().ok())
        .unwrap_or(0)
}

/// Which turn (1, 2 or 3) an activity input is. Read from the activity's
/// durable input, never from a counter in this process: after a restart the
/// replayed run must still name its turns correctly.
fn turn_of(input: &RunTurnInput) -> u8 {
    if input.session_id.is_none() {
        1
    } else if input.task.starts_with("Run the release checks:") {
        2
    } else {
        3
    }
}

/// diagrid_goose's turn activity, registered under its own name so the
/// workflow calls it, with this demo's log lines and the armed self-kill
/// around it.
async fn run_turn(
    ctx: ActivityContext,
    raw: Option<String>,
) -> dapr::workflow::Result<Option<String>> {
    let input: RunTurnInput = serde_json::from_str(raw.as_deref().unwrap_or("null"))?;
    let turn = turn_of(&input);
    match turn {
        1 => println!(">>> TURN 1: Goose is writing the release notes..."),
        2 => {
            let delay = delay_in(&input.task);
            match take_armed(ctx.orchestration_id()) {
                Some(seconds) => {
                    println!(
                        ">>> TURN 2: Goose is running the release checks over ~{delay}s, but this process kills itself {seconds}s into the run, as asked by kill_after_seconds. It resumes on restart."
                    );
                    // The clock starts with turn 2, not with the request, so the
                    // budget never has to cover turn 1.
                    tokio::spawn(async move {
                        tokio::time::sleep(Duration::from_secs(seconds)).await;
                        hard_exit(&format!(
                            ">>> crash: killing this process {seconds}s into the run, as asked by kill_after_seconds"
                        ));
                    });
                }
                None => println!(
                    ">>> TURN 2: Goose is running the release checks over ~{delay}s. KILL THE APP NOW to test crash recovery (POST /crash/kill, or kill -9). It resumes on restart."
                ),
            }
        }
        _ => println!(">>> TURN 3: Goose is adding the check results to the release notes..."),
    }

    let output = diagrid_goose::workflow::run_goose_turn_activity(ctx, raw).await?;

    if let Some(done) = output
        .as_deref()
        .and_then(|raw| serde_json::from_str::<RunTurnOutput>(raw).ok())
    {
        let what = match turn {
            1 => "release notes written",
            2 => "release checks finished",
            _ => "release notes updated",
        };
        println!(
            ">>> TURN {turn} COMPLETE: {what}, Goose session {}",
            done.session_id
        );
    }
    Ok(output)
}

#[derive(Clone)]
struct App {
    client: WorkflowSchedulingClient,
    goose: Arc<Goose>,
    delay_seconds: u64,
    wait_seconds: u64,
}

/// The one reply shape every crash demo in this repo returns.
fn reply(
    status: StatusCode,
    id: Option<&str>,
    result: Option<String>,
    message: Option<String>,
) -> Response {
    (
        status,
        Json(json!({ "id": id, "result": result, "message": message })),
    )
        .into_response()
}

/// A missing instance comes back as InstanceNotFound, or as a gRPC NotFound
/// from sidecars that report it that way. Anything else is a real failure.
fn is_not_found(err: &WorkflowError) -> bool {
    match err {
        WorkflowError::InstanceNotFound { .. } => true,
        WorkflowError::GrpcError(status) => status.code() == tonic::Code::NotFound,
        _ => false,
    }
}

async fn crash_run(State(app): State<App>, Json(body): Json<Value>) -> Response {
    let Some(id) = body["id"].as_str().filter(|id| !id.trim().is_empty()) else {
        return reply(
            StatusCode::BAD_REQUEST,
            None,
            None,
            Some("\"id\" is required: the workflow instance ID to run or attach to".to_string()),
        );
    };
    // The id also names the run's Goose workspace directory, and
    // goose::workspace() maps any other character to '_'. Accepting only these
    // characters keeps one id to one directory.
    if !id
        .chars()
        .all(|c| c.is_ascii_alphanumeric() || c == '-' || c == '_')
    {
        return reply(
            StatusCode::BAD_REQUEST,
            Some(id),
            None,
            Some("\"id\" may contain only letters, digits, '-' and '_'".to_string()),
        );
    }
    let mut client = app.client.clone();

    match client
        .fetch_workflow_metadata(id, FetchOptions::new())
        .await
    {
        Ok(_) => {
            println!(">>> Attaching to the existing run {id} instead of starting a second one")
        }
        Err(err) if is_not_found(&err) => {
            let Some(prompt) = body["prompt"].as_str().filter(|p| !p.trim().is_empty()) else {
                return reply(
                    StatusCode::BAD_REQUEST,
                    Some(id),
                    None,
                    Some("\"prompt\" is required to start a new run".to_string()),
                );
            };
            let workspace = match goose::workspace(id) {
                Ok(dir) => dir,
                Err(err) => {
                    return reply(
                        StatusCode::INTERNAL_SERVER_ERROR,
                        Some(id),
                        None,
                        Some(err.to_string()),
                    )
                }
            };
            let tasks = vec![
                prompt.to_string(),
                CHECKS_TASK.replace("{delay}", &app.delay_seconds.to_string()),
                UPDATE_TASK.to_string(),
            ];
            let options = match ScheduleOptions::new()
                .with_instance_id(id)
                .try_with_input(app.goose.workflow_input(workspace, tasks))
            {
                Ok(options) => options,
                Err(err) => {
                    return reply(
                        StatusCode::INTERNAL_SERVER_ERROR,
                        Some(id),
                        None,
                        Some(err.to_string()),
                    )
                }
            };
            // Arm before scheduling, so turn 2 cannot start ahead of it.
            if let Some(seconds) = body["kill_after_seconds"].as_u64() {
                arm(id, seconds);
            }
            if let Err(err) = client.schedule_workflow(WORKFLOW_NAME, options).await {
                take_armed(id);
                return reply(
                    StatusCode::INTERNAL_SERVER_ERROR,
                    Some(id),
                    None,
                    Some(err.to_string()),
                );
            }
            println!(">>> Started run {id}: 3 Goose turns, one durable activity each");
        }
        Err(err) => {
            return reply(
                StatusCode::INTERNAL_SERVER_ERROR,
                Some(id),
                None,
                Some(err.to_string()),
            )
        }
    }

    let waited = client
        .wait_for_workflow_completion_with_options(
            id,
            FetchOptions::new().with_fetch_payloads(true),
            Some(Duration::from_secs(app.wait_seconds)),
        )
        .await;
    match waited {
        Ok(done) if done.runtime_status == RuntimeStatus::Completed => {
            match serde_json::from_str::<GooseWorkflowOutput>(
                done.serialized_output.as_deref().unwrap_or_default(),
            ) {
                Ok(output) => reply(StatusCode::OK, Some(id), Some(output.final_response), None),
                Err(err) => reply(
                    StatusCode::INTERNAL_SERVER_ERROR,
                    Some(id),
                    None,
                    Some(format!("unreadable workflow output: {err}")),
                ),
            }
        }
        Ok(done) => reply(
            StatusCode::INTERNAL_SERVER_ERROR,
            Some(id),
            None,
            Some(format!(
                "run {id} ended {}: {}",
                done.runtime_status,
                done.failure_details.map(|f| f.message).unwrap_or_default()
            )),
        ),
        Err(WorkflowError::Timeout) => reply(
            StatusCode::ACCEPTED,
            Some(id),
            None,
            Some(format!(
                "run {id} is still going after {}s; send the same request again to attach to it",
                app.wait_seconds
            )),
        ),
        Err(err) => reply(
            StatusCode::INTERNAL_SERVER_ERROR,
            Some(id),
            None,
            Some(err.to_string()),
        ),
    }
}

async fn crash_kill() -> Response {
    hard_exit(">>> /crash/kill: killing this process to simulate a worker crash");
}

async fn health() -> Response {
    (StatusCode::OK, Json(json!({ "status": "ok" }))).into_response()
}

/// One access line per request (`POST /crash/run 200`), so the Diagrid probes
/// and the demo's own requests are visible in the app log.
async fn access_log(request: Request, next: Next) -> Response {
    let method = request.method().clone();
    let path = request.uri().path().to_string();
    let response = next.run(request).await;
    println!("{method} {path} {}", response.status().as_u16());
    response
}

#[tokio::main]
async fn main() -> anyhow::Result<()> {
    // diagrid_goose logs a warning when it resumes an interrupted turn.
    env_logger::Builder::from_env(env_logger::Env::default().default_filter_or("warn")).init();

    let goose = Goose::from_env()?;
    println!("Goose:     {}", goose.describe());

    let mut client = diagrid_goose::workflow_client().await?;
    // diagrid_goose's workflow, unchanged, and its turn activity wrapped in
    // the logging and self-kill above (diagrid_goose::register would add the
    // bare activity).
    let registry = client.registry_mut();
    registry.add_workflow(WORKFLOW_NAME, diagrid_goose::workflow::goose_workflow);
    registry.add_activity(ACTIVITY_NAME, run_turn);
    let _worker = client.start_worker().await?;

    let app = App {
        client: client.scheduling_client(),
        goose: Arc::new(goose),
        delay_seconds: env_u64("CRASH_DELAY_SECONDS", 10),
        wait_seconds: env_u64("CRASH_WAIT_SECONDS", 120),
    };
    let router = Router::new()
        .route("/", get(health))
        .route("/crash/run", post(crash_run))
        .route("/crash/kill", post(crash_kill))
        .with_state(app)
        .layer(middleware::from_fn(access_log));

    // Bound only after the worker has started, so GET / answering means a run
    // can be scheduled and picked up.
    let port = env_u64("APP_PORT", 8001);
    let listener = tokio::net::TcpListener::bind(("0.0.0.0", port as u16)).await?;
    println!("Crash demo listening on http://0.0.0.0:{port}");
    axum::serve(listener, router).await?;
    Ok(())
}
