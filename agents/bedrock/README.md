# Strands Agent on Amazon Bedrock AgentCore - Budget Analyst

This quickstart runs a Strands budget analyst agent as a durable workflow in Diagrid, and serves it with the HTTP contract of [Amazon Bedrock AgentCore Runtime](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/agents-tools-runtime.html). You run it on your machine first, then deploy it to AgentCore Runtime. AgentCore hosts the container and its sessions. Diagrid drives each run step by step and stores each result, so a run's progress and result are not lost when an AgentCore session ends.

It is the code from the [Amazon Bedrock AgentCore quickstart](https://docs.diagrid.io/integrations/aws-bedrock-agentcore/getting-started) and [Deploy a durable agent to AgentCore Runtime](https://docs.diagrid.io/integrations/aws-bedrock-agentcore/hosted-agents), plus a chat page for trying the agent from a browser.

## What This Quickstart Demonstrates

- **Strands on AgentCore**: The agent serves the AgentCore Runtime HTTP contract, `POST /invocations` and `GET /ping` on port 8080
- **Durable runs from a serverless host**: The container connects to Diagrid over the internet. There is no Dapr sidecar to run
- **A Bedrock model with no API key**: The agent calls its model through Amazon Bedrock with the AWS SDK's default credentials: your AWS CLI login locally, the execution role on AgentCore
- **Credentials kept out of the runtime definition**: The agent's Diagrid credentials live in AWS Secrets Manager. Only the container's execution role can read them
- **Conversation across invocations**: Invocations with the same session ID share one conversation, stored in Diagrid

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
cd agents/bedrock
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

To start and stop sessions only when the agent has work, and keep them running while it does, see [Diagrid-managed sessions](https://docs.diagrid.io/integrations/aws-bedrock-agentcore/diagrid-managed-sessions).

## Dependencies

`pyproject.toml` lists what the docs' `uv add "diagrid[awsbedrock,strands]==0.5.5" "strands-agents==1.69.0" "botocore[crt]"` adds. `botocore[crt]` lets the AWS SDK for Python use the credentials of `aws login`. `uv.lock` pins `opentelemetry-api` and `opentelemetry-sdk` to 1.45.0: `dapr-agents` 1.1.1 imports `LoggingHandler`, which `opentelemetry-sdk` 1.46.0 removed.

## Clean Up

Delete the stack, which deletes the Runtime and the execution role, the secret, the image repository and the Diagrid project:

```bash
aws cloudformation delete-stack --region "$AWS_REGION" --stack-name agentcore-quickstart-budget-planner
aws cloudformation wait stack-delete-complete --region "$AWS_REGION" --stack-name agentcore-quickstart-budget-planner
aws secretsmanager delete-secret --region "$AWS_REGION" --secret-id "$AGENT_SECRET_ARN" --force-delete-without-recovery
aws ecr delete-repository --repository-name agentcore-quickstart-budget-planner --region "$AWS_REGION" --force
rm -f response.json
diagrid project delete agentcore-quickstart
```
