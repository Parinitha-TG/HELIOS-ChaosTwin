(() => {
    const injectFaultBtn = document.getElementById("inject-fault-btn");
    const startBtn = document.getElementById("start-btn");
    const rollbackBtn = document.getElementById("rollback-btn");
    const loadingBanner = document.getElementById("loading-banner");
    const loadingText = document.getElementById("loading-text");
    const errorBanner = document.getElementById("error-banner");
    const successBanner = document.getElementById("success-banner");

    const statusBadge = document.getElementById("status-badge");
    const phaseValue = document.getElementById("phase-value");
    const runningBadge = document.getElementById("running-badge");
    const faultBadge = document.getElementById("fault-badge");
    const anomalyBadge = document.getElementById("anomaly-badge");
    const patchBadge = document.getElementById("patch-badge");
    const repairSourceBadge = document.getElementById("repair-source-badge");
    const verificationBadge = document.getElementById("verification-badge");
    const repairActionValue = document.getElementById("repair-action-value");
    const gateResultsValue = document.getElementById("gate-results-value");
    const llmModelValue = document.getElementById("llm-model-value");
    const llmDiagnosisText = document.getElementById("llm-diagnosis-text");
    const llmErrorText = document.getElementById("llm-error-text");
    const anomalyReasons = document.getElementById("anomaly-reasons");

    const baseP95 = document.getElementById("base-p95");
    const baseError = document.getElementById("base-error");
    const baseRps = document.getElementById("base-rps");
    const baseRequests = document.getElementById("base-requests");

    const afterP95 = document.getElementById("after-p95");
    const afterError = document.getElementById("after-error");
    const afterRps = document.getElementById("after-rps");
    const afterRequests = document.getElementById("after-requests");

    const patchDiff = document.getElementById("patch-diff");
    const verificationSummary = document.getElementById("verification-summary");
    const pytestOutput = document.getElementById("pytest-output");

    let pollTimer = null;

    function setBadge(el, text, variant) {
        el.textContent = text;
        el.className = `badge badge-${variant}`;
    }

    function showError(message) {
        if (!message) {
            errorBanner.classList.add("hidden");
            errorBanner.textContent = "";
            return;
        }
        errorBanner.textContent = message;
        errorBanner.classList.remove("hidden");
    }

    function showSuccess(message) {
        if (!message) {
            successBanner.classList.add("hidden");
            successBanner.textContent = "";
            return;
        }
        successBanner.textContent = message;
        successBanner.classList.remove("hidden");
    }

    function setLoading(isLoading, message = "Running workflow on Shadow Twin...") {
        if (isLoading) {
            loadingText.textContent = message;
            loadingBanner.classList.remove("hidden");
        } else {
            loadingBanner.classList.add("hidden");
        }
    }

    function formatMetrics(metrics, report, p95El, errEl, rpsEl, reqEl) {
        if (!metrics) {
            p95El.textContent = "--";
            errEl.textContent = "--";
            rpsEl.textContent = "--";
            reqEl.textContent = "Requests: --";
            return;
        }

        p95El.textContent = `${Number(metrics.p95_ms).toFixed(2)} ms`;
        errEl.textContent = `${(Number(metrics.error_rate) * 100).toFixed(2)}%`;
        rpsEl.textContent = `${Number(metrics.rps).toFixed(2)} req/s`;

        if (report) {
            reqEl.textContent =
                `Requests: ${report.total_requests} total ` +
                `(${report.successful_requests} ok, ${report.failed_requests} failed)`;
        } else {
            reqEl.textContent = "Requests: --";
        }
    }

    function renderState(state) {
        if (!state) return;

        const status = state.status || "idle";
        const phase = state.phase || "idle";
        phaseValue.textContent = phase;

        const statusVariantMap = {
            idle: "neutral",
            running: "info",
            succeeded: "success",
            no_action_needed: "success",
            rolled_back: "warning",
            failed: "danger",
        };
        setBadge(statusBadge, status, statusVariantMap[status] || "neutral");

        if (state.running) {
            setBadge(runningBadge, "Yes", "info");
            setLoading(true, `Running phase: ${phase}...`);
        } else {
            setBadge(runningBadge, "No", "neutral");
            setLoading(false);
        }

        if (state.fault_status === "enabled") {
            setBadge(faultBadge, "Enabled (500ms)", "warning");
        } else if (state.fault_status === "disabled") {
            setBadge(faultBadge, "Disabled", "success");
        } else {
            setBadge(faultBadge, "Unknown", "neutral");
        }

        if (state.anomaly_detected === true) {
            setBadge(anomalyBadge, "Detected", "warning");
        } else if (state.anomaly_detected === false) {
            setBadge(anomalyBadge, "None", "success");
        } else {
            setBadge(anomalyBadge, "Pending", "neutral");
        }

        repairActionValue.textContent = state.repair_action || "None yet";

        const sourceMap = {
            gemini_llm: ["Gemini LLM", "info"],
            runtime_fallback: ["Runtime Fallback", "warning"],
            runtime_fault: ["Runtime Fault", "info"],
            code_patch: ["Code Patch", "info"],
        };
        const sourceInfo = sourceMap[state.repair_source];
        if (sourceInfo) {
            setBadge(repairSourceBadge, sourceInfo[0], sourceInfo[1]);
        } else {
            setBadge(repairSourceBadge, "None", "neutral");
        }

        const gates = state.gate_results;
        if (!gates) {
            gateResultsValue.textContent = "Not run yet";
        } else if (!gates.attempted) {
            gateResultsValue.textContent = `Skipped (${gates.message || "N/A"})`;
        } else {
            const fmtGate = (val) =>
                val === true ? "PASS" : val === false ? "FAIL" : "N/A";
            gateResultsValue.textContent =
                `Syntax: ${fmtGate(gates.syntax)} | ` +
                `Security: ${fmtGate(gates.security)} | ` +
                `Scope: ${fmtGate(gates.scope)} — ${gates.message || ""}`;
        }

        llmModelValue.textContent = state.llm_model || "--";
        llmDiagnosisText.textContent =
            state.llm_diagnosis || "No Gemini diagnosis yet.";
        if (state.llm_error) {
            llmErrorText.textContent = `Gemini / Gate Note: ${state.llm_error}`;
            llmErrorText.classList.remove("hidden");
        } else {
            llmErrorText.textContent = "";
            llmErrorText.classList.add("hidden");
        }

        anomalyReasons.innerHTML = "";
        if (Array.isArray(state.anomaly_reasons) && state.anomaly_reasons.length > 0) {
            state.anomaly_reasons.forEach((reason) => {
                const li = document.createElement("li");
                li.textContent = reason;
                anomalyReasons.appendChild(li);
            });
            anomalyReasons.classList.remove("hidden");
        } else {
            anomalyReasons.classList.add("hidden");
        }

        const repairApplied = Boolean(
            state.patch_applied ||
                (state.anomaly_detected === true &&
                    state.fault_status === "disabled" &&
                    (state.repair_source === "runtime_fault" ||
                        state.repair_source === "runtime_fallback"))
        );
        if (repairApplied) {
            setBadge(patchBadge, "Yes", "success");
        } else {
            setBadge(patchBadge, "No", "neutral");
        }

        const verification = state.verification;
        if (!verification) {
            setBadge(verificationBadge, "Pending", "neutral");
            verificationSummary.textContent = "No verification results yet.";
            pytestOutput.textContent = "Pytest output will appear here after verification.";
        } else {
            if (verification.success) {
                setBadge(verificationBadge, "Passed", "success");
            } else if (verification.rollback_success) {
                setBadge(verificationBadge, "Failed (Rolled Back)", "warning");
            } else {
                setBadge(verificationBadge, "Failed", "danger");
            }

            const perf = verification.performance_validation;
            const perfText = perf
                ? ` | Performance: ${perf.accepted ? "Accepted" : "Rejected"} (${perf.message || ""})`
                : "";
            const testText = `Pytest: ${verification.tests_success ? "Passed" : "Failed"}`;
            verificationSummary.textContent = `${testText}${perfText} — ${verification.message || ""}`;

            const combinedOutput = [verification.stdout, verification.stderr]
                .filter(Boolean)
                .join("\n--- STDERR ---\n");
            pytestOutput.textContent = combinedOutput || "No pytest output captured.";
        }

        formatMetrics(
            state.baseline_metrics,
            state.baseline_report,
            baseP95,
            baseError,
            baseRps,
            baseRequests
        );
        formatMetrics(
            state.post_repair_metrics,
            state.post_repair_report,
            afterP95,
            afterError,
            afterRps,
            afterRequests
        );

        patchDiff.textContent =
            state.patch_diff ||
            (state.repair_mode === "runtime_fault"
                ? state.repair_action || "Runtime fault toggle mode (no source file diff)."
                : "No patch diff generated yet.");

        showError(state.error || "");

        const canRollback =
            Boolean(state.backup_file) ||
            ((state.repair_mode === "runtime_fault" ||
                state.repair_source === "runtime_fallback") &&
                state.fault_status === "disabled");
        injectFaultBtn.disabled = Boolean(state.running);
        startBtn.disabled = Boolean(state.running);
        rollbackBtn.disabled = Boolean(state.running) || !canRollback;
    }

    async function handleInjectFault() {
        showError("");
        showSuccess("");
        injectFaultBtn.disabled = true;
        setLoading(true, "Enabling 500 ms fault on Shadow Twin...");

        try {
            const res = await fetch("/fault/inject", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ enabled: true }),
            });
            const data = await res.json();
            if (!res.ok) {
                throw new Error(data.detail || `Fault injection failed (HTTP ${res.status})`);
            }
            if (data.state) {
                renderState(data.state);
            }
            showSuccess(
                (data.fault && data.fault.message) ||
                    "Controlled 500 ms fault enabled on Shadow Twin."
            );
        } catch (err) {
            showError(err.message || "Failed to inject fault.");
        } finally {
            setLoading(false);
            injectFaultBtn.disabled = false;
        }
    }

    async function fetchStatus() {
        const res = await fetch("/status", { cache: "no-store" });
        if (!res.ok) {
            throw new Error(`Status check failed (HTTP ${res.status})`);
        }
        return res.json();
    }

    function stopPolling() {
        if (pollTimer !== null) {
            clearInterval(pollTimer);
            pollTimer = null;
        }
    }

    function startPolling() {
        stopPolling();
        pollTimer = setInterval(async () => {
            try {
                const state = await fetchStatus();
                renderState(state);
                if (!state.running) {
                    stopPolling();
                }
            } catch (err) {
                showError(err.message || "Failed to refresh workflow status.");
            }
        }, 1000);
    }

    async function handleStartWorkflow() {
        showError("");
        showSuccess("");
        startBtn.disabled = true;
        rollbackBtn.disabled = true;
        setLoading(true, "Starting Shadow Twin chaos test & healing workflow...");
        startPolling();

        try {
            const res = await fetch("/workflow/demo", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
            });
            const data = await res.json();
            if (!res.ok) {
                throw new Error(data.detail || `Workflow failed (HTTP ${res.status})`);
            }
            renderState(data);
            if (data.status === "succeeded") {
                showSuccess("Self-healing completed: Shadow Twin patch verified.");
            } else if (data.status === "no_action_needed") {
                showSuccess("Baseline is within thresholds; no patch needed.");
            }
        } catch (err) {
            showError(err.message || "Failed to execute workflow.");
        } finally {
            stopPolling();
            setLoading(false);
            try {
                const latest = await fetchStatus();
                renderState(latest);
            } catch {
                startBtn.disabled = false;
            }
        }
    }

    async function handleRollback() {
        const confirmed = window.confirm(
            "Are you sure you want to roll back the Shadow Twin file to its backup?"
        );
        if (!confirmed) return;

        showError("");
        showSuccess("");
        rollbackBtn.disabled = true;
        setLoading(true, "Rolling back Shadow Twin patch...");

        try {
            const res = await fetch("/rollback", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({}),
            });
            const data = await res.json();
            if (!res.ok) {
                throw new Error(data.detail || `Rollback failed (HTTP ${res.status})`);
            }
            if (data.state) {
                renderState(data.state);
            }
            showSuccess(data.message || "Rollback completed successfully.");
        } catch (err) {
            showError(err.message || "Failed to roll back patch.");
        } finally {
            setLoading(false);
        }
    }

    injectFaultBtn.addEventListener("click", handleInjectFault);
    startBtn.addEventListener("click", handleStartWorkflow);
    rollbackBtn.addEventListener("click", handleRollback);

    Promise.all([
        fetchStatus(),
        fetch("/fault-status", { cache: "no-store" })
            .then((r) => (r.ok ? r.json() : null))
            .catch(() => null),
    ])
        .then(([state, faultInfo]) => {
            if (faultInfo && typeof faultInfo.fault_enabled === "boolean") {
                state.fault_status = faultInfo.fault_enabled ? "enabled" : "disabled";
            }
            renderState(state);
            if (state.running) {
                startPolling();
            }
        })
        .catch((err) => {
            showError(`Unable to load controller status: ${err.message}`);
        });
})();
