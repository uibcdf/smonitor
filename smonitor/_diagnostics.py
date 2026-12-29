"""Catalog for SMonitor's own diagnostics."""

CODES = {
    "SMONITOR-DIAGNOSTIC-OBSERVATION-INVALID": {
        "message": "Diagnostic observation requires a bounded operation ID and selection.",
        "user_hint": (
            "Use nonempty strings up to 256 characters, provider roots without dots, "
            "at most 1024 entries per selection and a max_events value from 1 to 1024."
        ),
    },
    "SMONITOR-OBSERVATION-INVALID": {
        "message": "Observation selection or bounds are invalid.",
        "user_hint": "Use supported targets, explicit scope and positive bounded limits.",
    },
    "SMONITOR-DISCOVERY-INVALID": {
        "message": "The call discovery scope or ranking options are invalid.",
        "user_hint": "Supply 1–32 package names, wall, cpu or calls, a limit from 1 to 64 and a candidate budget from 1 to 4096.",
    },
    "SMONITOR-OBSERVATION-UNSUPPORTED": {
        "message": "The requested observation backend is unavailable.",
        "user_hint": "Check the documented interpreter and operating-system capability boundary.",
    },
    "SMONITOR-OBSERVATION-CONFLICT": {
        "message": "Observation resources are already owned or their ownership changed.",
        "user_hint": "Select an unused tool slot or an independent owned process family.",
    },
    "SMONITOR-OBSERVATION-IO": {
        "message": "Observation could not start or finish its bounded resource operation.",
        "user_hint": "Inspect the retained operation and coverage status before retrying.",
    },
    "SMONITOR-BOTTLENECK-INPUT": {
        "message": "The selected-call observation is unavailable or inconsistent.",
        "user_hint": "Supply an intact local smonitor.call-observation@1 report saved after the scope closed.",
    },
    "SMONITOR-BOTTLENECK-OPTIONS": {
        "message": "The bottleneck ranking options are invalid.",
        "user_hint": "Choose wall, cpu or calls and a row limit from 1 to 64.",
    },
    "SMONITOR-CAPTURE-INVALID": {
        "message": "Diagnostic capture policy or safe metadata is invalid.",
        "user_hint": "Use boolean policy fields and at most 32 bounded primitive metadata fields.",
    },
    "SMONITOR-CONFIG-HANDLER-INVALID": {
        "message": (
            "handlers[{index}] requires an instance with a callable handle(event, profile=...). "
            "Use handler names only in route send_to lists."
        ),
    },
    "SMONITOR-CONFIG-RATE-INVALID": {
        "message": (
            "FILTERS[{index}].rate_limit requires keep/total with a positive total "
            "and 0 <= keep <= total. Optional @seconds must be finite and nonnegative."
        ),
    },
    "SMONITOR-CONFIG-USER-CONSOLE-ONCE-INVALID": {
        "message": "CODES[{code}].user_console_once must be a boolean",
    },
    "SMONITOR-CONFIG-PROFILING-SERIES-INVALID": {
        "message": "profiling_max_series must be a nonnegative integer.",
    },
    "SMONITOR-METADATA-ONLY": {
        "message": "Diagnostic details omitted by capture policy.",
    },
    "SMONITOR-NATIVE-FAILURE": {
        "message": "Operation failed; native exception details omitted by capture policy.",
    },
    "SMONITOR-SIGNAL-FALLBACK": {
        "message": "SMonitor signal {stage} failed for {signal}.",
        "dev_message": "SMonitor signal {stage} failed for {signal}: {detail}",
    },
    "SMONITOR-HANDLER-DEGRADED": {
        "message": "Handler '{name}' reached error threshold ({count}/{threshold}) and is considered degraded.",
    },
    "SMONITOR-WARNING-COALESCED": {
        "message": "Coalesced repeated warning events.",
    },
    "SMONITOR-EVENT-DUPLICATE-SUMMARY": {
        "message": "Duplicate events were summarized.",
    },
    "SMONITOR-BUNDLE-SELECTION-INVALID": {
        "message": "Invalid identity bundle selection; use a nonnegative event limit and approved code identifiers.",
    },
    "SMONITOR-BUNDLE-CORRELATION-INVALID": {
        "message": "An identity bundle correlation ID must be a string.",
    },
    "SMONITOR-BUNDLE-COMPARISON-INVALID": {
        "message": "Invalid bundle comparison input.",
        "user_hint": "Compare two rich bundles or two supported identity bundles with consistent coverage.",
    },
    "SMONITOR-BUNDLE-PROFILING-INPUT": {
        "message": "A profiling comparison input could not be read.",
        "user_hint": "Use local rich bundles or supported Sentinel snapshots or receipts.",
    },
    "SMONITOR-BUNDLE-PROFILING-POLICY": {
        "message": "The profiling policy is invalid or unavailable.",
        "user_hint": "Supply the policy schema, an explicit workload ID, and one set of bounds per span.",
    },
    "SMONITOR-BUNDLE-ATOMIC-INPUT": {
        "message": "Atomic export requires a single .json or .jsonl file without event append.",
        "user_hint": "Choose the path to the complete bundle file.",
    },
    "SMONITOR-BUNDLE-ATOMIC-WRITE": {
        "message": "The atomic bundle could not be published.",
        "user_hint": "Check the destination and its permissions. Use --force to replace an existing file.",
    },
    "SMONITOR-BUNDLE-RENDER-INVALID": {
        "message": "The HTML renderer could not read the bundle or its event rows.",
        "user_hint": "Use a rich bundle JSON file and supply --events only for its separate JSONL file.",
    },
    "SMONITOR-BUNDLE-GUIDANCE-INVALID": {
        "message": "The diagnostic guidance file could not be read.",
        "user_hint": "Use a JSON list with distinct code, source, and argument combinations, an action, and an optional HTTPS documentation link.",
    },
    "SMONITOR-BUNDLE-GUIDANCE-INPUT": {
        "message": "The bundle is unavailable or has an unsupported format for diagnostic guidance.",
        "user_hint": "Use a rich bundle JSON file and supply --events only for its separate JSONL file.",
    },
    "SMONITOR-BUNDLE-GUIDANCE-CORRELATION": {
        "message": "The guidance correlation ID is invalid.",
        "user_hint": "Pass the exact nonempty correlation ID assigned to the tool attempt.",
    },
    "SMONITOR-BUNDLE-GUIDANCE-COMPARISON": {
        "message": "The attempt comparison options are invalid.",
        "user_hint": "Supply two distinct visible correlation IDs. Use --previous-events with --previous. Use passed or failed for --retry-check and approve only visible cause codes.",
    },
    "SMONITOR-BUNDLE-RENDER-EXISTS": {
        "message": "The report destination already exists.",
        "user_hint": "Choose a new path for --out.",
    },
    "SMONITOR-BUNDLE-RENDER-WRITE": {
        "message": "The HTML report could not be written.",
        "user_hint": "Choose a writable path for --out.",
    },
    "SMONITOR-BUNDLE-HISTORY-INVALID": {
        "message": "The history directory has no readable snapshot inventory.",
        "user_hint": "Select a directory with run folders that each contain a bundle.json file.",
    },
    "SMONITOR-BUNDLE-HISTORY-REFERENCE": {
        "message": "The selected reference run is unavailable.",
        "user_hint": "Use the name of a run folder containing bundle.json for --reference.",
    },
    "SMONITOR-BUNDLE-HISTORY-RUN-INVALID": {
        "message": "The history could not read run {run}.",
        "user_hint": "Check that the run has a rich bundle JSON file and valid selected event rows.",
    },
    "SMONITOR-BUNDLE-HISTORY-SERVE": {
        "message": "The local history server is unavailable.",
        "user_hint": "Keep the server running or start it again. Omit the port to select a free one.",
    },
    "SMONITOR-BUNDLE-SNAPSHOT-INPUT": {
        "message": "The input could not be read as a rich support bundle.",
        "user_hint": "Select the bundle.json from a local rich export.",
    },
    "SMONITOR-BUNDLE-SNAPSHOT-SELECTION": {
        "message": "The Sentinel snapshot selection contains invalid identifiers or too many entries.",
        "user_hint": "Select at most 128 diagnostic codes and 128 function or span names.",
    },
    "SMONITOR-BUNDLE-RECEIVE-INPUT": {
        "message": "The input is not a valid Sentinel exchange snapshot of at most 64 KiB.",
        "user_hint": "Use the JSON file produced by smonitor prepare-share.",
    },
    "SMONITOR-BUNDLE-RECEIVE-TOKEN": {
        "message": "The Sentinel writer token file is invalid or unavailable.",
        "user_hint": "Supply a local file with one random URL-safe token of 32–128 characters.",
    },
    "SMONITOR-BUNDLE-RECEIVE-WRITERS": {
        "message": "The Sentinel writer registry is invalid or unavailable.",
        "user_hint": "Use a local JSON object mapping producer identifiers to distinct random URL-safe tokens.",
    },
    "SMONITOR-BUNDLE-PRUNE-STORAGE": {
        "message": "The Sentinel receipt is unavailable or could not be checked for cleanup.",
        "user_hint": "Use the writable local receiving directory with valid Sentinel receipts.",
    },
    "SMONITOR-BUNDLE-SEND-CONNECTION": {
        "message": "Sentinel could not reach the local receiver.",
        "user_hint": "Check the receiver and its loopback port before retrying the same revision.",
    },
    "SMONITOR-BUNDLE-SEND-AUTH": {
        "message": "The local receiver rejected the writer credential.",
        "user_hint": "Check the token file and the run's producer prefix.",
    },
    "SMONITOR-BUNDLE-SEND-CONFLICT": {
        "message": "The local receiver reported a revision or writer conflict.",
        "user_hint": "Check the last accepted revision and any active write before retrying.",
    },
    "SMONITOR-BUNDLE-SEND-REFUSED": {
        "message": "The local receiver did not accept the snapshot.",
        "user_hint": "Check the receiver configuration and storage before retrying.",
    },
    "SMONITOR-BUNDLE-TEAM-RECEIPT": {
        "message": "The team history requires a validated receipt for run {run}.",
        "user_hint": "Use smonitor receive to populate the team history with prepared snapshots.",
    },
    "SMONITOR-BUNDLE-RECEIVE-KEY": {
        "message": "The Sentinel run identifier or revision is invalid.",
        "user_hint": "Use a lower-case run identifier and a positive integer revision.",
    },
    "SMONITOR-BUNDLE-RECEIVE-REVISION": {
        "message": "The snapshot would replace a newer revision or change an existing revision.",
        "user_hint": "Retry the same revision with identical data or use a higher revision for an update.",
    },
    "SMONITOR-BUNDLE-RECEIVE-BUSY": {
        "message": "Another process is receiving a snapshot for this run.",
        "user_hint": "Retry the same submission once the current receive finishes.",
    },
    "SMONITOR-BUNDLE-RECEIVE-STORAGE": {
        "message": "The snapshot could not be stored in the selected local history.",
        "user_hint": "Use a writable history directory with valid Sentinel receipts.",
    },
    "SMONITOR-PROVIDER-INVALID": {
        "message": "Provider diagnostic declarations are invalid.",
        "user_hint": "Validate the provider's CODES and SIGNALS before registration.",
    },
    "SMONITOR-PROVIDER-CONFLICT": {
        "message": "Provider diagnostic declarations conflict with registered definitions.",
        "user_hint": "Use distinct code and signal names or identical shared definitions.",
    },
    "SMONITOR-PROVIDER-IDENTITY": {
        "message": "Provider identity is already registered with different declarations.",
        "user_hint": "Use a unique provider identity and keep its declarations stable.",
    },
}


class ObservationError(ValueError):
    """An observation rejected before changing the caller's execution policy."""

    def __init__(self, code, *, extra=None):
        self.code = code
        self.extra = extra or {}
        entry = CODES[code]
        super().__init__(entry["message"] + " " + entry["user_hint"])


class ProviderRegistrationError(ValueError):
    """Registration rejected before catalog state was changed."""

    def __init__(self, code, *, extra=None):
        self.code = code
        self.extra = extra or {}
        entry = CODES[code]
        super().__init__(entry["message"] + " " + entry["user_hint"])


class CapturePolicyError(ValueError):
    code = "SMONITOR-CAPTURE-INVALID"

    def __init__(self):
        entry = CODES[self.code]
        super().__init__(entry["message"] + " " + entry["user_hint"])


class BundleComparisonError(ValueError):
    code = "SMONITOR-BUNDLE-COMPARISON-INVALID"

    def __init__(self):
        entry = CODES[self.code]
        super().__init__(entry["message"] + " " + entry["user_hint"])


class ProfilingComparisonError(BundleComparisonError):
    code = "SMONITOR-BUNDLE-PROFILING-INPUT"


class ProfilingPolicyError(BundleComparisonError):
    code = "SMONITOR-BUNDLE-PROFILING-POLICY"


class BundleRenderError(ValueError):
    """The requested bundle could not be rendered to the specified path."""

    def __init__(self, code, *, run=None):
        self.code = code
        entry = CODES[code]
        super().__init__(entry["message"].format(run=run) + " " + entry["user_hint"])


class AtomicBundleError(ValueError):
    def __init__(self, code):
        self.code = code
        entry = CODES[code]
        super().__init__(entry["message"] + " " + entry["user_hint"])
