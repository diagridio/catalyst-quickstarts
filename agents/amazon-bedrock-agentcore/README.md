# Strands Agent on Amazon Bedrock AgentCore - Budget Analyst

This quickstart runs a Strands budget analyst agent as a durable workflow in Diagrid, and serves it with the HTTP contract of [Amazon Bedrock AgentCore Runtime](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/agents-tools-runtime.html). You run it on your machine first, then deploy it to AgentCore Runtime. AgentCore hosts the container and its sessions. Diagrid drives each run step by step and stores each result, so a run's progress and result are not lost when an AgentCore session ends.

It is the code from the [Amazon Bedrock AgentCore quickstart](https://docs.diagrid.io/integrations/aws-bedrock-agentcore/getting-started) and [Deploy a durable agent to AgentCore Runtime](https://docs.diagrid.io/integrations/aws-bedrock-agentcore/hosted-agents), and the steps of [Let Diagrid start and stop your agent's AgentCore sessions](https://docs.diagrid.io/integrations/aws-bedrock-agentcore/diagrid-managed-sessions), plus a chat page for trying the agent from a browser.

## What This Quickstart Demonstrates

- **Strands on AgentCore**: The agent serves the AgentCore Runtime HTTP contract, `POST /invocations` and `GET /ping` on port 8080
- **Durable runs from a serverless host**: The container connects to Diagrid over the internet. There is no Dapr sidecar to run
- **A Bedrock model with no API key**: The agent calls its model through Amazon Bedrock with the AWS SDK's default credentials: your AWS CLI login locally, the execution role on AgentCore
- **Credentials kept out of the runtime definition**: The agent's Diagrid credentials live in AWS Secrets Manager. Only the container's execution role can read them
- **Conversation across invocations**: Invocations with the same session ID share one conversation, stored in Diagrid
- **Diagrid-managed sessions**: Diagrid starts an AgentCore session when the agent has work and stops it when there is none, with no AWS credentials stored in Diagrid. A run survives a crashed session

## Files

| File | What it is |
|------|------------|
| `main.py` | The agent: its tool, its model and its prompt. It hands the Strands agent to the Diagrid runner `DaprWorkflowAgentRunner`, and serves the runner with `AgentcoreRunner` from the Diagrid package, plus the chat page at `GET /chat` |
| `chat.html` | A chat page for trying the agent from a browser. See [Chat in the Browser](#chat-in-the-browser) |
| `Dockerfile`, `.dockerignore` | The `linux/arm64` image AgentCore Runtime runs |
| `template.yaml` | A CloudFormation template that creates the execution role and the AgentCore Runtime |
| `test.http` | The requests from step 7, for the VS Code [REST Client](https://marketplace.visualstudio.com/items?itemName=humao.rest-client) extension |
| `test_main.py` | A unit test that `main.py` serves the chat page beside `/ping`. Run it with `uv run --with httpx python -m unittest` |

## Prerequisites

- A [Diagrid account](https://catalyst.diagrid.io/) and the [Diagrid CLI](https://docs.diagrid.io/getting-started/local-installation#diagrid-cli), version 1.146.0 or later
- [Python 3.13](https://www.python.org/downloads/) and [uv](https://docs.astral.sh/uv/#installation)
- An AWS account in a [region where AgentCore is available](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/agentcore-regions.html), and the [AWS CLI v2](https://docs.aws.amazon.com/cli/latest/userguide/getting-started-install.html). Locally the agent calls its model with your AWS CLI login, so that identity needs `bedrock:InvokeModelWithResponseStream` on the model. To deploy, it needs permission to create an ECR repository, a secret and a CloudFormation stack with an IAM role and an AgentCore Runtime
- [Access to the Bedrock model](https://docs.aws.amazon.com/bedrock/latest/userguide/model-access.html) you pick, in your region. The model must [support tool use](https://docs.aws.amazon.com/bedrock/latest/userguide/conversation-inference-supported-models-features.html)
- [Docker](https://docs.docker.com/get-docker/) with `buildx`. AgentCore Runtime runs only `linux/arm64` images
- [jq](https://jqlang.org/download/)

## 1. Log in to Diagrid

```bash
diagrid login
```

## 2. Create the Diagrid Project and the Agent's ID

Create a Diagrid project with a managed key-value store, and set it as the default project for the Diagrid CLI. The managed workflow store that holds the state of every agent run is included by default:

```bash
diagrid project create agentcore-quickstart --deploy-managed-kv --wait --use
```

Create the agent's ID, the agent's workload identity. The agent connects to Diagrid with the ID's Diagrid credentials:

```bash
diagrid agent create budget-planner --wait
```

## 3. Install the Dependencies

```bash
cd agents/amazon-bedrock-agentcore
uv sync
```

## 4. Configure the AWS Account

The agent calls Bedrock with the AWS SDK's default credentials, which are your AWS CLI login. There is no model API key to set. Log in with your AWS Management Console credentials, or with `aws sso login` if your organization uses IAM Identity Center, and check which identity the agent will use:

```bash
aws login
aws sts get-caller-identity
```

Set the region to call Bedrock in and the model ID:

```bash
export AWS_REGION="us-east-1"
export BEDROCK_MODEL_ID="us.amazon.nova-lite-v1:0"
```

`BEDROCK_MODEL_ID` takes a model ID or an inference profile ID. For example:

| Model | `BEDROCK_MODEL_ID` |
|-------|--------------------|
| Amazon Nova Lite | `us.amazon.nova-lite-v1:0` |
| Amazon Nova Pro | `us.amazon.nova-pro-v1:0` |
| Anthropic Claude Sonnet 4.6 | `global.anthropic.claude-sonnet-4-6` |

An ID that starts with `us.`, `eu.`, `apac.` or `global.` is a [cross-region inference profile](https://docs.aws.amazon.com/bedrock/latest/userguide/inference-profiles-support.html). Pick the prefix that matches `AWS_REGION`: a `us.` profile works only from a US region. Anthropic models need a one-time use case form before an account's first call.

To cap the length of each model response, also set `BEDROCK_MAX_TOKENS`, for example to `1024`. A response that reaches the limit is cut off.

The agent calls the model with temperature 0, which makes Amazon Nova call the tool reliably.

## 5. Configure the Diagrid Connection

The agent connects to Diagrid with the project's endpoints and the agent's Diagrid credentials. Read them into the environment, in the same terminal:

```bash
export DAPR_GRPC_ENDPOINT="$(diagrid project get agentcore-quickstart -o json | jq -r .status.endpoints.grpc.url)"
export DAPR_HTTP_ENDPOINT="$(diagrid project get agentcore-quickstart -o json | jq -r .status.endpoints.http.url)"
export DAPR_API_TOKEN="$(diagrid agent get budget-planner -o json | jq -r '.status.appIds[0].status.apiToken')"
```

## 6. Run the Agent Locally

```bash
uv run python main.py
```

Wait for the log line `Uvicorn running on http://0.0.0.0:8080`.

## 7. Invoke the Agent

Open a new terminal and send the request AgentCore would send, with a session ID in the header:

```bash
curl -X POST http://localhost:8080/invocations \
  -H "Content-Type: text/plain" \
  -H "X-Amzn-Bedrock-AgentCore-Runtime-Session-Id: local-session-0123456789abcdef0123" \
  -d 'Calculate the budget for a corporate event with venue, catering, and entertainment'
```

The request waits until the run ends. The response holds the workflow ID, which is the session ID, the run's status and the agent's answer:

```json
{
  "instance_id": "local-session-0123456789abcdef0123",
  "status": "COMPLETED",
  "result": "Here's the budget breakdown for your corporate event:\n\n- **Venue**: $3,500\n- **Catering**: $2,250\n- **Entertainment**: $1,500\n\n**Total**: $7,250 …"
}
```

The exact wording of `result` depends on the model. For example, Amazon Nova models start it with their reasoning in a `<thinking>` block. The agent takes the whole request body as the task, so the request is plain text.

Send a follow-up with the same session ID:

```bash
curl -X POST http://localhost:8080/invocations \
  -H "Content-Type: text/plain" \
  -H "X-Amzn-Bedrock-AgentCore-Runtime-Session-Id: local-session-0123456789abcdef0123" \
  -d 'Recalculate without entertainment'
```

The answer drops the entertainment line and recalculates the totals. The Strands runner keeps the session's messages, tool calls and tool results included, in the `kvstore` state store under `strands-budget-planner-<session ID>-messages`. Each run loads them before its first model call and saves them when it ends, keeping the newest 40 messages. Because they are in Diagrid, the conversation survives a crash or a new container.

### Chat in the Browser

The agent serves a chat page at [http://localhost:8080/chat](http://localhost:8080/chat). Each tab of the page is a session with its own session ID, so its messages share one conversation. Each message is a `POST /invocations` with the message as a plain-text body. Cancel stops waiting for the answer, and the run keeps going in Diagrid. Reconnect sends `{}`, which answers with the result of the session's run. To try the page without the agent, open `chat.html` from disk and select **Use a mock agent** in the session settings.

## 8. Inspect the Execution

Every invocation ran as a workflow under the `budget-planner` ID. List the executions, and print the latest run of the session and its steps:

```bash
diagrid workflow list --project agentcore-quickstart --id budget-planner
diagrid workflow get local-session-0123456789abcdef0123 --id budget-planner --project agentcore-quickstart
```

The workflow ID is the session ID, and the workflow name is `dapr.strands.BudgetPlanner.workflow`. A new task in a session replaces the session's finished run, so the list shows only the latest run of each session. In the output, look at:

- **Status and timing**: `status`, `startAt`, `endAt` and `executionTimeMs` under `execution`.
- **Input and output**: `execution.input` holds this run's task and the session ID, and `execution.output` holds the answer under `result` and the run's tool calls under `tool_calls`.
- **Steps**: `strands_load_history` reads the session's earlier messages, a `strands_call_model` step runs for each model call, a `strands_execute_tool` step runs for each `calculate_budget` call, and `strands_save_history` stores the updated messages.

The conversation is in the `kvstore` state store. Print it:

```bash
diagrid call state get strands-budget-planner-local-session-0123456789abcdef0123-messages --component kvstore --id budget-planner --project agentcore-quickstart
```

Press `Ctrl+C` in the terminal that runs the agent before you go on.

## 9. Build and Push the Image

Set your account ID and the ECR repository. The steps below use `AWS_REGION` from step 4: the stack is deployed in that region, and the agent calls Bedrock there:

```bash
export AWS_ACCOUNT_ID="$(aws sts get-caller-identity --query Account --output text)"
export ECR_REPO="$AWS_ACCOUNT_ID.dkr.ecr.$AWS_REGION.amazonaws.com/agentcore-quickstart-budget-planner"
```

AgentCore Runtime [requires the image to be in Amazon ECR](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/getting-started-custom.html#bedrock-agentcore-runtime-requirements). Create the repository, log in to it, and build and push a `linux/arm64` image. `docker buildx create --use` is needed once, so that `buildx` can build for another architecture:

```bash
aws ecr create-repository --repository-name agentcore-quickstart-budget-planner --region "$AWS_REGION"
aws ecr get-login-password --region "$AWS_REGION" \
  | docker login --username AWS --password-stdin "$AWS_ACCOUNT_ID.dkr.ecr.$AWS_REGION.amazonaws.com"
docker buildx create --use
docker buildx build --platform linux/arm64 -t "$ECR_REPO:v1" --push .
```

To check the image before you deploy it, run it with the values from steps 4 and 5, and send it the request from step 7. `-e NAME` with no value copies the variable from your terminal, so the secrets don't appear on the command line. The container has no AWS login of its own, so first export your AWS CLI login's temporary credentials into the terminal. On an x86 machine, running a `linux/arm64` image needs QEMU emulation, as described in Docker's [multi-platform builds](https://docs.docker.com/build/building/multi-platform/). Without it, skip this check:

```bash
eval "$(aws configure export-credentials --format env)"
docker run --rm --platform linux/arm64 -p 8080:8080 \
  -e DAPR_GRPC_ENDPOINT -e DAPR_HTTP_ENDPOINT -e DAPR_API_TOKEN \
  -e AWS_REGION -e AWS_ACCESS_KEY_ID -e AWS_SECRET_ACCESS_KEY -e AWS_SESSION_TOKEN \
  -e BEDROCK_MODEL_ID -e BEDROCK_MAX_TOKENS \
  "$ECR_REPO:v1"
```

## 10. Store the Secret

Store the agent's Diagrid credentials as a JSON secret. The value goes into a file only you can read, the AWS CLI reads that file, and the file is deleted, so the value doesn't appear on a command line, as the [Secrets Manager guidance for the AWS CLI](https://docs.aws.amazon.com/secretsmanager/latest/userguide/security_cli-exposure-risks.html) recommends:

```bash
(umask 077 && jq -n --arg token "$DAPR_API_TOKEN" '{DAPR_API_TOKEN: $token}' > secret.json)
aws secretsmanager create-secret --name agentcore-quickstart/budget-planner --region "$AWS_REGION" \
  --secret-string file://secret.json
shred -u secret.json
export AGENT_SECRET_ARN="$(aws secretsmanager describe-secret --secret-id agentcore-quickstart/budget-planner \
  --region "$AWS_REGION" --query ARN --output text)"
```

If `shred` isn't installed, delete the file with `rm secret.json`.

The Runtime gets only the secret's ARN, in `AGENT_SECRET_ARN`. At startup, `AgentcoreRunner` reads the secret with the execution role and loads its keys into the environment, before the Dapr SDK reads them. That is why `main.py` imports `diagrid.agent.awsbedrock` first.

## 11. Deploy the AgentCore Runtime

[`template.yaml`](./template.yaml) creates the execution role and the Runtime. The role's trust policy and permissions are the [AgentCore Runtime execution role](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/runtime-permissions.html#runtime-permissions-execution-role) from the AWS documentation, with three changes:

- ECR access is limited to the `agentcore-quickstart-budget-planner` repository.
- The agent may read its one secret.
- The workload access token statement is left out, because the agent doesn't use AgentCore Identity.

The `BedrockModelInvocation` statement is the one from the AWS documentation. It allows foundation models in every region, which a cross-region inference profile needs, and the inference profiles of your account in the stack's region.

The Runtime uses the `PUBLIC` network mode, because the container connects out to Diagrid. Only the endpoints, the region, the model settings and the secret's ARN go into the Runtime definition.

Deploy the stack, and read the Runtime's ARN from its outputs. The template names the role, so deploying it needs `CAPABILITY_NAMED_IAM`. Run the lookup again in any new terminal before the steps below:

```bash
aws cloudformation deploy --region "$AWS_REGION" --stack-name agentcore-quickstart-budget-planner \
  --template-file template.yaml --capabilities CAPABILITY_NAMED_IAM \
  --parameter-overrides "ImageUri=$ECR_REPO:v1" "AgentSecretArn=$AGENT_SECRET_ARN" \
    "DaprGrpcEndpoint=$DAPR_GRPC_ENDPOINT" "DaprHttpEndpoint=$DAPR_HTTP_ENDPOINT" \
    "BedrockModelId=$BEDROCK_MODEL_ID" "BedrockMaxTokens=$BEDROCK_MAX_TOKENS"
export RUNTIME_ARN="$(aws cloudformation describe-stacks --region "$AWS_REGION" \
  --stack-name agentcore-quickstart-budget-planner \
  --query "Stacks[0].Outputs[?OutputKey=='RuntimeArn'].OutputValue" --output text)"
echo "$RUNTIME_ARN"
aws bedrock-agentcore-control get-agent-runtime --region "$AWS_REGION" \
  --agent-runtime-id "${RUNTIME_ARN##*/}" --query status --output text
```

The ARN starts with `arn:aws:bedrock-agentcore:`, and the status is `READY`. An empty `RUNTIME_ARN` makes the invocation below fail with `404 UnknownOperationException`.

The template has two more parameters:

| Parameter | What it does |
|-----------|--------------|
| `KeepAlive` | `true` makes `/ping` answer `HealthyBusy` once the worker has started, which keeps each session running until Diagrid stops it or it reaches its maximum lifetime. Default `false` |
| `LongRunSeconds` | Above `0`, adds the slow `check_vendor_availability` tool, so a run lasts long enough to interrupt and watch it recover. Each vendor check takes this many seconds. Default `0` |

## 12. Invoke the Hosted Agent

A request waits for the run's answer. Send `{}` in the same session to collect the result of a run whose request failed or timed out. The runtime session ID must be at least 33 characters long. Invoke the Runtime with a new session ID:

```bash
export SESSION_ID="budget-planner-$(uuidgen)"
aws bedrock-agentcore invoke-agent-runtime \
  --region "$AWS_REGION" \
  --agent-runtime-arn "$RUNTIME_ARN" \
  --runtime-session-id "$SESSION_ID" \
  --content-type text/plain \
  --accept application/json \
  --cli-binary-format raw-in-base64-out \
  --payload 'Calculate the budget for a corporate event with venue, catering, and entertainment' \
  response.json && jq . response.json
```

The first request of a session takes longer, because AgentCore starts a microVM for it. The CLI prints the call's metadata, and the response holds the workflow ID, its status and the agent's answer:

```json
{
  "instance_id": "budget-planner-50e0376b-0d63-438d-bb5d-e6c44f6360a1",
  "status": "COMPLETED",
  "result": "Here's the budget breakdown for your corporate event:\n\n- **Venue**: $3,500\n- **Catering**: $2,250\n- **Entertainment**: $1,500\n\n**Total**: $7,250 …"
}
```

Invocations with the same `SESSION_ID` go to the same AgentCore session and continue its conversation, as in step 7.

## 13. View the Workflow in Diagrid

The invocation ran as a workflow under the `budget-planner` ID, with the session ID as its workflow ID:

```bash
diagrid workflow list --project agentcore-quickstart --id budget-planner
diagrid workflow get "$SESSION_ID" --id budget-planner --project agentcore-quickstart
```

The steps in the history ran inside the AgentCore session, and their results are stored in your Diagrid project. Step 8 explains what to look at in the output.

## Diagrid-Managed Sessions

With Diagrid-managed sessions, Diagrid runs the agent in an AgentCore session only while the agent has work. Diagrid calls this serverless compute: it's what the `--compute` options of the Diagrid CLI set up. Your clients start runs through Diagrid, not through AgentCore. When the agent has pending work and no worker is connected, Diagrid starts an AgentCore session, whose container connects as the agent's worker. When the agent has had no work for a cooldown period, Diagrid stops the session.

The steps below attach serverless compute to the Runtime from step 11, and run the agent's front end on your machine. They need permission in the AWS account to create an IAM role, an IAM OIDC identity provider and a CloudFormation stack.

How it works:

- **When a worker starts.** The agent has pending or in-flight work, such as a run a client started, and no worker is connected. Diagrid starts one worker. A worker that crashes is replaced.
- **When a worker stops.** The agent has had no pending and no in-flight work for the cooldown, 300 seconds by default. Work that arrives in bursts keeps the worker.
- **How Diagrid reaches AWS.** Diagrid gets a short-lived token for the agent's ID from the region's OIDC issuer, and exchanges it with AWS STS for credentials of an IAM role in your account. The role trusts only this agent's ID, and may only start and stop sessions of one Runtime. CloudTrail records the agent's SPIFFE ID as the web identity of each call.
- **Which code a worker runs.** By default, Diagrid invokes the Runtime's `DEFAULT` endpoint, so new workers run the Runtime's newest version. You can pin a version with a named endpoint. See [Pin a Code Version](#pin-a-code-version).

Diagrid starts a worker by invoking a new session with an empty JSON body, `{}`. The container must not connect to Diagrid when the process starts, must start the worker on the first `POST /invocations` and nothing on a repeated one, must answer `HealthyBusy` on `GET /ping` while the worker runs, and must never stop the worker on its own. `AgentcoreRunner` takes care of all of this.

## 14. Keep Worker Sessions Running

Set `AGENT_WORKER_KEEPALIVE` on the Runtime, so that a session answers `HealthyBusy` once its worker runs. The session then runs until Diagrid stops it, or until the Runtime's maximum lifetime, 8 hours by default. Deploy the stack from step 11 again, with `KeepAlive` set to `true`. The other parameters keep their values:

```bash
aws cloudformation deploy --region "$AWS_REGION" --stack-name agentcore-quickstart-budget-planner \
  --template-file template.yaml --capabilities CAPABILITY_NAMED_IAM \
  --parameter-overrides KeepAlive=true
```

Every worker is replaced when it reaches the Runtime's maximum lifetime. Work it holds goes back to the queue and runs on the next worker, and an activity longer than the maximum lifetime can't complete.

Check that the Runtime is `READY` again, as in step 11.

From now on, a session you start yourself with `invoke-agent-runtime`, as in step 12, also keeps running. Its worker stays connected to Diagrid and takes the agent's runs, so Diagrid doesn't start a session of its own. If you invoked the Runtime after this step, stop that session, using the session ID of that invocation:

```bash
aws bedrock-agentcore stop-runtime-session --region "$AWS_REGION" --agent-runtime-arn "$RUNTIME_ARN" --runtime-session-id "$SESSION_ID"
```

## 15. Generate the AWS Setup

`diagrid agent compute setup` writes the IAM resources that let Diagrid start and stop sessions of the Runtime, as a CloudFormation template or as Terraform:

- An IAM OIDC identity provider for the issuer of each region the project runs in.
- An IAM role, named `diagrid-budget-planner-invoker`, that trusts the agent's ID in each of those regions, and only that ID.
- A policy on the role that allows `bedrock-agentcore:InvokeAgentRuntime` and `bedrock-agentcore:StopRuntimeSession` on the Runtime and its endpoints.

Generate the CloudFormation template:

```bash
diagrid agent compute setup budget-planner --project agentcore-quickstart \
  --compute aws-agentcore --compute-agentcore-runtime-arn "$RUNTIME_ARN" \
  --output cloudformation > invoker.yaml
```

Without `--output`, the command writes Terraform. `--role-name` sets another name for the role.

An AWS account has one IAM OIDC provider per issuer, shared by every agent that uses the account in that region. If the account already has one for the region's issuer, remove it from the template, or import it, before you apply. A project in a region group gets one provider and one trust entry per member region, so trust keeps working when the project fails over.

## 16. Apply the Setup

The template names the role, so deploying it needs `CAPABILITY_NAMED_IAM`. Deploy the stack and read the role's ARN from its outputs:

```bash
aws cloudformation deploy --region "$AWS_REGION" --stack-name diagrid-budget-planner-invoker \
  --template-file invoker.yaml --capabilities CAPABILITY_NAMED_IAM
export INVOKER_ROLE_ARN="$(aws cloudformation describe-stacks --region "$AWS_REGION" \
  --stack-name diagrid-budget-planner-invoker \
  --query "Stacks[0].Outputs[?OutputKey=='RoleArn'].OutputValue" --output text)"
echo "$INVOKER_ROLE_ARN"
```

The ARN ends with `role/diagrid-budget-planner-invoker`.

## 17. Attach the Serverless Compute

Attach the Runtime and the role to the agent:

```bash
diagrid agent update budget-planner --project agentcore-quickstart \
  --compute aws-agentcore \
  --compute-agentcore-runtime-arn "$RUNTIME_ARN" \
  --compute-agentcore-role-arn "$INVOKER_ROLE_ARN"
diagrid agent get budget-planner --project agentcore-quickstart -o json | jq '.status.appIds[0].spec.compute'
```

The compute settings show the provider `awsAgentCore` with the Runtime ARN, the `DEFAULT` endpoint and the role ARN, and the scaling settings.

## 18. Run the Front End

The front end starts runs through Diagrid and executes none of them. It is the same `main.py`, with `AGENT_WORKER` set to `false`. With the variables from steps 4 and 5 set:

```bash
AGENT_WORKER=false uv run python main.py
```

The front end and the workers must run the same `main.py`, because the worker reads the agent's prompt, model and tools from it.

## 19. Send a Task

From another terminal, create a new session ID and send the request from step 7 with it:

```bash
export SESSION_ID="serverless-$(uuidgen)"
curl -X POST http://localhost:8080/invocations \
  -H "Content-Type: text/plain" \
  -H "X-Amzn-Bedrock-AgentCore-Runtime-Session-Id: $SESSION_ID" \
  -d 'Calculate the budget for a corporate event with venue, catering, and entertainment'
```

The front end starts the run and waits. Diagrid sees the pending run, starts an AgentCore session, and gives the run to its worker once it connects. The answer has the same shape as in step 7. The first answer takes longer than a later one, because a session has to start. The [chat page](#chat-in-the-browser) at http://localhost:8080/chat works the same way through the front end.

## 20. Watch the Worker Start and Stop

Follow the worker's logs in CloudWatch. The log group is named after the Runtime and its endpoint:

```bash
aws logs tail "/aws/bedrock-agentcore/runtimes/${RUNTIME_ARN##*/}-DEFAULT" --region "$AWS_REGION" --since 30m --follow
```

When Diagrid starts a worker, the logs show the worker connecting to Diagrid with `Successfully connected to … Waiting for work items...`, followed by Diagrid's start request, `"POST /invocations HTTP/1.1" 200 OK`. When Diagrid stops the worker, the logs end with `Worker shutdown completed` and `Finished server process`.

The run is a workflow under the `budget-planner` ID, as in step 8, and its steps ran in the AgentCore session.

Leave the agent idle for longer than the cooldown. Diagrid stops the session. In CloudWatch, the `ActiveSessionCount` metric in the `AWS/Bedrock-AgentCore` namespace drops back, and has no data while no session runs.

## 21. Simulate a Crash

Stop the worker's AgentCore session in the middle of a run. Diagrid sees the agent's pending work and no connected worker, starts a new session, and the run continues from its last completed step. The front end's request waits through the crash and gets the answer.

### Make the Runs Longer

The agent finishes a run in a few seconds, too fast to interrupt. `main.py` has a slow tool for this, `check_vendor_availability`, which is off unless `LONG_RUN_SECONDS` is set. Deploy the stack again with `LongRunSeconds` set to `30`, so the workers check each item's vendor for 30 seconds. The image doesn't change, and the front end doesn't need the setting:

```bash
aws cloudformation deploy --region "$AWS_REGION" --stack-name agentcore-quickstart-budget-planner \
  --template-file template.yaml --capabilities CAPABILITY_NAMED_IAM \
  --parameter-overrides LongRunSeconds=30
```

A worker that is already running keeps the settings it started with, and takes the next run. Leave the agent idle for longer than the cooldown, or stop that worker's session as shown below, before you continue.

### Start a Long Run

Send a task with a new session ID, as in step 19:

```bash
export SESSION_ID="crash-demo-$(uuidgen)"
curl -X POST http://localhost:8080/invocations \
  -H "Content-Type: text/plain" \
  -H "X-Amzn-Bedrock-AgentCore-Runtime-Session-Id: $SESSION_ID" \
  -d 'Calculate the budget for a corporate event with venue, catering, and entertainment, and check vendor availability'
```

The run takes about two minutes, and the request waits for its answer. Leave it running.

### Stop the Worker's Session

Watch the logs from step 20. When they show `check_vendor_availability(venue): done` and then `check_vendor_availability(catering): started`, stop the worker's session from another terminal, in the `agents/amazon-bedrock-agentcore` folder with the same variables set.

Diagrid starts worker sessions with session IDs of its own, not the `SESSION_ID` your request sent. Each session writes to a log stream named `runtime-logs-<session ID>`, so the newest such stream names the worker's session:

```bash
WORKER_SESSION="$(aws logs describe-log-streams --region "$AWS_REGION" \
  --log-group-name "/aws/bedrock-agentcore/runtimes/${RUNTIME_ARN##*/}-DEFAULT" \
  --order-by LastEventTime --descending --limit 5 \
  --query "logStreams[?starts_with(logStreamName,'runtime-logs-')] | [0].logStreamName" \
  --output text | sed 's/^runtime-logs-//')"
echo "$WORKER_SESSION"
aws bedrock-agentcore stop-runtime-session --region "$AWS_REGION" \
  --agent-runtime-arn "$RUNTIME_ARN" --runtime-session-id "$WORKER_SESSION"
```

### Watch the Run Recover

- **The old worker disconnects.** Its log stream shows `Disconnected from …` at once. Its container can still finish the tool call it was running before AgentCore ends it. Diagrid discards that result.
- **Diagrid starts a new worker.** The agent still has work and no connected worker, so Diagrid starts a session, within seconds to half a minute. A new `runtime-logs-…` stream shows `Successfully connected to … Waiting for work items...`, then `check_vendor_availability(catering): started` at once. The venue check isn't repeated.
- **The request gets its answer.** The front end's request returns `COMPLETED`, with the budget and the availability of all three vendors. Nothing retried it.

Print the run's history:

```bash
diagrid workflow get "$SESSION_ID" --id budget-planner --project agentcore-quickstart
```

Every step has one `TaskCompleted` event. The steps that completed before the crash, the model calls, `calculate_budget` and the venue check, ran once. Their results came from the run's history. The catering check was interrupted, so it ran again from its start on the new worker: its `TaskScheduled` and `TaskCompleted` events are before and after the crash. Activities run at least once, so a tool with side effects must be safe to run twice.

To turn long runs off again, deploy the stack with `LongRunSeconds=0`.

## Pin a Code Version

Every update of the Runtime creates a new version, and the `DEFAULT` endpoint moves to it. With `DEFAULT`, every new worker runs the newest version, and workers already running keep the version they started with.

To pin a version, create a named endpoint of the Runtime that points at that version, and set it on the agent:

```bash
diagrid agent update budget-planner --project agentcore-quickstart --compute-agentcore-endpoint-name <endpoint-name>
```

Changing the endpoint name replaces the running workers. Moving a named endpoint to another version doesn't: set the endpoint name again to replace them. `--compute-agentcore-endpoint-name DEFAULT` goes back to the newest version.

## Troubleshooting Diagrid-Managed Sessions

| Symptom | Cause and fix |
|---------|---------------|
| `diagrid agent update` fails with `Region "<region>" does not support serverless compute` | A region of the project doesn't support serverless compute, for example because it runs an older version or has serverless compute turned off. |
| The worker doesn't start, and the agent's runs stay pending | Diagrid stops starting workers after several consecutive failed starts. After you fix the cause, change any compute setting with `diagrid agent update` to start workers again. |
| Starts fail with `AccessDeniedException` on `InvokeAgentRuntime` | The role may not invoke that Runtime. AWS gives the same error when the Runtime ARN names a Runtime that doesn't exist. Compare the Runtime ARN with the `Resource` of the role's policy: `aws iam get-role-policy --role-name diagrid-budget-planner-invoker --policy-name start-stop-agentcore-sessions`. |
| Deploying `invoker.yaml` fails with `AWS::EarlyValidation::ResourceExistenceCheck` | A role named `diagrid-budget-planner-invoker` already exists in the AWS account, created for another agent named `budget-planner`. IAM role names are unique in an account across all regions. Delete that role if nothing uses it, or change `RoleName` in `invoker.yaml`. The next steps read the role's ARN from the stack's outputs. |
| Starts fail with `IDPCommunicationError` | AWS STS can't reach the region's OIDC issuer. |
| Starts fail with `Received error (500) from runtime` | The container's `/invocations` failed. Read the worker's logs in CloudWatch. |

## Update the Image

Pushing a new image doesn't change the Runtime. [Each update to the Runtime creates a new version](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/agent-runtime-versioning.html), and the `DEFAULT` endpoint that `invoke-agent-runtime` uses moves to it. A session that started before the update keeps running the version it started with, so invoke with a new session ID to reach the new image.

Build and push the image with a new tag, such as `v2`, as in step 9. The ECR login is [valid for 12 hours](https://docs.aws.amazon.com/AmazonECR/latest/userguide/docker-push-ecr-image.html), so log in again if it has expired. Then deploy the stack again with the new image. A parameter you leave out keeps its current value:

```bash
aws cloudformation deploy --region "$AWS_REGION" --stack-name agentcore-quickstart-budget-planner \
  --template-file template.yaml --capabilities CAPABILITY_NAMED_IAM \
  --parameter-overrides "ImageUri=$ECR_REPO:v2"
```

Check that the Runtime is `READY` and runs the new image:

```bash
aws bedrock-agentcore-control get-agent-runtime --region "$AWS_REGION" --agent-runtime-id "${RUNTIME_ARN##*/}" \
  --query '{status: status, version: agentRuntimeVersion, image: agentRuntimeArtifact.containerConfiguration.containerUri}'
```

## Rotate the Credentials

The container reads the secret when an AgentCore session starts. To rotate the agent's Diagrid credentials, set the new value in `DAPR_API_TOKEN`, and write it to the secret as in step 10, with `put-secret-value` in place of `create-secret`. Sessions that start after the update use the new value:

```bash
(umask 077 && jq -n --arg token "$DAPR_API_TOKEN" '{DAPR_API_TOKEN: $token}' > secret.json)
aws secretsmanager put-secret-value --region "$AWS_REGION" --secret-id "$AGENT_SECRET_ARN" \
  --secret-string file://secret.json
shred -u secret.json
```

## How Sessions Run

- **Each session is a workflow worker.** Each session's container connects to Diagrid as a worker of `budget-planner` on its first invocation. Diagrid gives a run to any connected worker of the ID, so a session's run can execute in another session's container.
- **AgentCore ends idle sessions.** AgentCore [stops a session](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/runtime-sessions.html#session-lifecycle) after 15 minutes without activity, or 8 hours after it started. Both are defaults that the Runtime's lifecycle configuration can change. A request waiting for a run keeps the session active. When no request is waiting, the idle timeout stops the session, even if its worker is executing a run. The run keeps its state in Diagrid, and resumes as soon as a container of the Runtime is connected, or, if none is, when the next invocation starts one.
- **A request waits for its run, up to 14 minutes.** AgentCore [allows a synchronous request 15 minutes](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/bedrock-agentcore-limits.html#invocation-limits), so `AgentcoreRunner` answers before that. A run that takes longer keeps running in Diagrid, and the request returns `202` with `{"status": "RUNNING"}`. Send `{}` in the same session to collect the result.
- **The conversation is stored in Diagrid.** The Strands runner keeps each session's messages, tool calls and tool results included, in the project's `kvstore` state store, so a new session container continues the same conversation.
- **Usage events.** The Diagrid package sends one anonymous usage event per process, so one for each session's container. It holds versions, the platform and the agent framework, and no prompts, IDs or hostnames. To turn it off, add `DO_NOT_TRACK: "1"` to the Runtime's `EnvironmentVariables` in `template.yaml`, and deploy the stack again.

To start and stop sessions only when the agent has work, and keep them running while it does, see [Diagrid-Managed Sessions](#diagrid-managed-sessions).

## Dependencies

`pyproject.toml` lists what the docs' `uv add "diagrid[awsbedrock,strands]==0.5.5" "strands-agents==1.69.0" "botocore[crt]" "opentelemetry-sdk<1.46"` adds. `botocore[crt]` lets the AWS SDK for Python use the credentials of `aws login`. `opentelemetry-sdk` is pinned below 1.46 because `dapr-agents` 1.1.1, which the Diagrid package installs, imports `LoggingHandler`, which `opentelemetry-sdk` 1.46.0 removed. Remove the pin once a `dapr-agents` release supports `opentelemetry-sdk` 1.46.

## Clean Up

If you attached serverless compute, detach it from the agent, which stops the workers already running, and delete the invoker stack, which deletes the role, its policy and the OIDC provider:

```bash
diagrid agent update budget-planner --project agentcore-quickstart --remove-compute
aws cloudformation delete-stack --region "$AWS_REGION" --stack-name diagrid-budget-planner-invoker
aws cloudformation wait stack-delete-complete --region "$AWS_REGION" --stack-name diagrid-budget-planner-invoker
```

Stop the front end with `Ctrl+C`. Delete the hosted agent's stack, which deletes the Runtime and the execution role, the secret, the image repository and the Diagrid project:

```bash
aws cloudformation delete-stack --region "$AWS_REGION" --stack-name agentcore-quickstart-budget-planner
aws cloudformation wait stack-delete-complete --region "$AWS_REGION" --stack-name agentcore-quickstart-budget-planner
aws secretsmanager delete-secret --region "$AWS_REGION" --secret-id "$AGENT_SECRET_ARN" --force-delete-without-recovery
aws ecr delete-repository --repository-name agentcore-quickstart-budget-planner --region "$AWS_REGION" --force
rm -f response.json invoker.yaml
diagrid project delete agentcore-quickstart
```
