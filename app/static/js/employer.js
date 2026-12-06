(() => {
  const listingForm = document.querySelector("#listing-form");
  const applicantForm = document.querySelector("#applicant-search-form");
  if (!listingForm || !applicantForm) return;

  const applyModeInput = document.querySelector("#apply-mode");
  const externalUrlField = document.querySelector("#external-url-field");
  const externalUrlInput = document.querySelector("#external-url");
  const listingFeedback = document.querySelector("#listing-feedback");
  const applicantFeedback = document.querySelector("#applicant-feedback");
  const applicantResults = document.querySelector("#applicant-results");
  const listingSubmitButton = listingForm.querySelector('button[type="submit"]');
  const applicantSearchButton = applicantForm.querySelector('button[type="submit"]');

  const statusActions = new Map([
    ["submitted", [{ action: "mark_reviewed", label: "Mark reviewed" }]],
    ["reviewed", [{ action: "shortlist", label: "Shortlist" }]],
    [
      "shortlisted",
      [
        { action: "reject", label: "Reject" },
        { action: "hire", label: "Hire" },
      ],
    ],
  ]);
  let currentApplicants = [];
  let currentListingId = null;

  function showFeedback(element, message, isError = false) {
    element.textContent = message;
    element.hidden = false;
    element.classList.toggle("is-error", isError);
    element.setAttribute("role", isError ? "alert" : "status");
    element.setAttribute("aria-live", isError ? "assertive" : "polite");
  }

  function clearFeedback(element) {
    element.textContent = "";
    element.hidden = true;
    element.classList.remove("is-error");
    element.setAttribute("role", "status");
    element.setAttribute("aria-live", "polite");
  }

  function setButtonBusy(button, label, isBusy) {
    const labelElement = button.querySelector(".workspace-action-label");
    if (!labelElement) return;
    if (!button.dataset.defaultLabel) {
      button.dataset.defaultLabel = labelElement.textContent;
    }
    button.disabled = isBusy;
    labelElement.textContent = isBusy ? label : button.dataset.defaultLabel;
  }

  async function apiRequest(url, method = "GET", body) {
    const headers = { Accept: "application/json" };
    if (body !== undefined) headers["Content-Type"] = "application/json";

    let response;
    try {
      response = await fetch(url, {
        method,
        cache: "no-store",
        credentials: "same-origin",
        headers,
        body: body === undefined ? undefined : JSON.stringify(body),
      });
    } catch {
      throw new Error("Could not reach the server. Check your connection and try again.");
    }

    if (response.status === 401) {
      throw new Error("Your session has expired. Sign in again to continue.");
    }

    let result;
    try {
      result = await response.json();
    } catch {
      throw new Error(
        `The server returned an unreadable response (${response.status}). Please try again.`,
      );
    }

    if (!result || typeof result !== "object") {
      throw new Error("The server returned an invalid response.");
    }

    if (!response.ok) {
      const validationDetails = Array.isArray(result.detail)
        ? result.detail
            .map((error) => (typeof error?.msg === "string" ? error.msg : ""))
            .filter(Boolean)
            .join(" ")
        : "";
      const detail =
        typeof result.detail === "string"
          ? result.detail
          : validationDetails || `Request failed with status ${response.status}.`;
      throw new Error(detail);
    }
    if (result.ok === false) {
      throw new Error(result.error || "The request could not be completed.");
    }
    return result;
  }

  function syncApplyMode() {
    const isExternal = applyModeInput.value === "external";
    externalUrlField.hidden = !isExternal;
    externalUrlInput.required = isExternal;
  }

  function appendText(parent, tagName, className, value) {
    const element = document.createElement(tagName);
    if (className) element.className = className;
    element.textContent = value;
    parent.append(element);
    return element;
  }

  function appendApplicationDetails(parent, title, value, attachment) {
    const details = document.createElement("details");
    const summary = document.createElement("summary");
    const text = document.createElement("p");
    summary.textContent = title;
    text.className = "workspace-applicant-text";
    text.textContent = attachment
      ? `Uploaded file: ${attachment.filename}`
      : value || "No information provided.";
    details.append(summary, text);
    if (attachment && typeof attachment.url === "string") {
      const link = document.createElement("a");
      link.className = "workspace-attachment-link";
      link.href = attachment.url;
      link.download = "";
      link.textContent = `Download ${title.toLowerCase()}`;
      details.append(link);
    }
    parent.append(details);
  }

  function renderApplicant(application) {
    const article = document.createElement("article");
    article.className = "workspace-applicant";

    const heading = document.createElement("div");
    heading.className = "workspace-applicant-heading";
    appendText(heading, "h4", "", `Application #${application.id}`);
    const statusBadge = appendText(
      heading,
      "span",
      "workspace-status-badge",
      application.status,
    );
    statusBadge.dataset.status = application.status;
    article.append(heading);

    appendText(
      article,
      "p",
      "workspace-applicant-meta",
      `Graduate ID #${application.graduate_id}`,
    );
    const documents = Array.isArray(application.documents)
      ? application.documents
      : [];
    appendApplicationDetails(
      article,
      "Cover letter",
      application.cover_letter,
      documents.find((item) => item.document_type === "cover_letter"),
    );
    appendApplicationDetails(
      article,
      "Resume",
      application.resume_text,
      documents.find((item) => item.document_type === "resume"),
    );

    const actions = document.createElement("div");
    actions.className = "workspace-transition-actions";
    const availableActions = statusActions.get(application.status) || [];
    if (availableActions.length === 0) {
      appendText(
        actions,
        "p",
        "workspace-applicant-meta",
        "No further status changes are available.",
      );
    } else {
      for (const transition of availableActions) {
        const button = document.createElement("button");
        button.className = "workspace-transition-action";
        button.type = "button";
        button.textContent = transition.label;
        button.addEventListener("click", () =>
          advanceApplication(application, transition.action, button),
        );
        actions.append(button);
      }
    }
    article.append(actions);
    return article;
  }

  function renderApplicants() {
    applicantResults.replaceChildren();
    appendText(
      applicantResults,
      "h3",
      "workspace-results-title",
      `Applicants for listing #${currentListingId}`,
    );

    if (currentApplicants.length === 0) {
      appendText(
        applicantResults,
        "p",
        "workspace-applicant-meta",
        "No applicants have submitted applications for this listing yet.",
      );
      return;
    }

    for (const application of currentApplicants) {
      applicantResults.append(renderApplicant(application));
    }
  }

  listingForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (!listingForm.reportValidity()) return;

    clearFeedback(listingFeedback);
    setButtonBusy(listingSubmitButton, "Submitting…", true);
    const formData = new FormData(listingForm);
    const applyMode = String(formData.get("apply_mode"));
    const body = {
      title: String(formData.get("title")).trim(),
      company: String(formData.get("company")).trim(),
      description: String(formData.get("description")).trim(),
      apply_mode: applyMode,
      deadline: String(formData.get("deadline")),
      external_url:
        applyMode === "external"
          ? String(formData.get("external_url")).trim()
          : null,
    };

    try {
      const result = await apiRequest("/api/employer/listings", "POST", body);
      if (!Number.isSafeInteger(result.listing_id) || result.status !== "pending") {
        throw new Error("The server did not confirm the listing submission.");
      }
      listingForm.reset();
      syncApplyMode();
      showFeedback(
        listingFeedback,
        `Listing #${result.listing_id} submitted and awaiting administrator review.`,
      );
    } catch (error) {
      showFeedback(
        listingFeedback,
        error instanceof Error ? error.message : "Could not submit the listing.",
        true,
      );
    } finally {
      setButtonBusy(listingSubmitButton, "Submitting…", false);
    }
  });

  applicantForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (!applicantForm.reportValidity()) return;

    clearFeedback(applicantFeedback);
    applicantResults.replaceChildren();
    currentApplicants = [];
    const formData = new FormData(applicantForm);
    const listingId = Number(formData.get("listing_id"));
    if (!Number.isSafeInteger(listingId) || listingId < 1) {
      showFeedback(applicantFeedback, "Enter a valid listing ID.", true);
      return;
    }

    setButtonBusy(applicantSearchButton, "Loading…", true);
    try {
      const result = await apiRequest(`/api/listings/${listingId}/applicants`);
      if (!Array.isArray(result.applicants)) {
        throw new Error("The server returned an invalid applicant list.");
      }
      currentListingId = listingId;
      currentApplicants = result.applicants;
      renderApplicants();
      showFeedback(
        applicantFeedback,
        `${currentApplicants.length} applicant${currentApplicants.length === 1 ? "" : "s"} loaded.`,
      );
    } catch (error) {
      showFeedback(
        applicantFeedback,
        error instanceof Error ? error.message : "Could not load applicants.",
        true,
      );
    } finally {
      setButtonBusy(applicantSearchButton, "Loading…", false);
    }
  });

  async function advanceApplication(application, action, button) {
    const originalLabel = button.textContent;
    button.disabled = true;
    button.textContent = "Updating…";
    clearFeedback(applicantFeedback);

    try {
      const result = await apiRequest(
        `/api/applications/${application.id}/transition`,
        "POST",
        { action },
      );
      if (!result.application || typeof result.application.status !== "string") {
        throw new Error("The server did not confirm the status update.");
      }
      currentApplicants = currentApplicants.map((item) =>
        item.id === result.application.id ? result.application : item,
      );
      renderApplicants();
      showFeedback(
        applicantFeedback,
        `Application #${result.application.id} updated to ${result.application.status}.`,
      );
    } catch (error) {
      showFeedback(
        applicantFeedback,
        error instanceof Error ? error.message : "Could not update the application.",
        true,
      );
    } finally {
      if (button.isConnected) {
        button.disabled = false;
        button.textContent = originalLabel;
      }
    }
  }

  applyModeInput.addEventListener("change", syncApplyMode);
  syncApplyMode();
})();
