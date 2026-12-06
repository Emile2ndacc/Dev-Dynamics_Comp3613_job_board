(() => {
  const maxApplicationFileSize = 10 * 1024 * 1024;
  const acceptedApplicationFile = /\.(pdf|docx?)$/i;
  const workspace = document.querySelector("#graduate-workspace");
  const jobsHome = document.querySelector("#jobs-home");
  if (!workspace && !jobsHome) return;

  const isEligible = (workspace || jobsHome).dataset.eligible === "true";
  const jobsFeedback = document.querySelector("#jobs-feedback");
  const jobListings = document.querySelector("#job-listings");
  const refreshJobsButton = document.querySelector("#refresh-jobs");
  const applicationsFeedback = document.querySelector("#applications-feedback");
  const myApplications = document.querySelector("#my-applications");
  const refreshApplicationsButton = document.querySelector("#refresh-applications");
  const subscribeButton = document.querySelector("#subscribe-button");
  const subscriptionFeedback = document.querySelector("#subscription-feedback");
  const currentJobs = new Map();
  let applicationRows = null;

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
    if (!button) return;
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
    const isFormData = body instanceof FormData;
    if (body !== undefined && !isFormData) {
      headers["Content-Type"] = "application/json";
    }

    let response;
    try {
      response = await fetch(url, {
        method,
        cache: "no-store",
        credentials: "same-origin",
        headers,
        body:
          body === undefined
            ? undefined
            : isFormData
              ? body
              : JSON.stringify(body),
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

  function appendText(parent, tagName, className, value) {
    const element = document.createElement(tagName);
    if (className) element.className = className;
    element.textContent = value;
    parent.append(element);
    return element;
  }

  function createCompanyMark(companyName) {
    const mark = document.createElement("span");
    mark.className = "workspace-company-mark";
    mark.setAttribute("aria-hidden", "true");
    const initial =
      typeof companyName === "string" ? companyName.trim().charAt(0).toUpperCase() : "";
    if (initial) {
      mark.textContent = initial;
      return mark;
    }

    const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    svg.setAttribute("viewBox", "0 0 24 24");
    svg.classList.add("workspace-company-fallback");
    const briefcase = document.createElementNS("http://www.w3.org/2000/svg", "rect");
    briefcase.setAttribute("x", "3.5");
    briefcase.setAttribute("y", "7.5");
    briefcase.setAttribute("width", "17");
    briefcase.setAttribute("height", "12");
    briefcase.setAttribute("rx", "2");
    const details = document.createElementNS("http://www.w3.org/2000/svg", "path");
    details.setAttribute(
      "d",
      "M8 7.5V5.8a1.8 1.8 0 0 1 1.8-1.8h4.4A1.8 1.8 0 0 1 16 5.8v1.7M3.5 12h17M10 12v2h4v-2",
    );
    svg.append(briefcase, details);
    mark.append(svg);
    return mark;
  }

  function addActionLink(parent, label, href) {
    const link = document.createElement("a");
    link.className = "workspace-card-action workspace-external-action";
    link.href = href;
    link.target = "_blank";
    link.rel = "noopener noreferrer";
    link.append(document.createTextNode(label));
    appendText(link, "span", "", "↗");
    link.lastElementChild.setAttribute("aria-hidden", "true");
    parent.append(link);
  }

  function createApplyForm(job) {
    const details = document.createElement("details");
    details.className = "workspace-job-apply";
    appendText(
      details,
      "summary",
      "workspace-job-button workspace-job-button-primary",
      "Apply on HireBoard",
    );

    const form = document.createElement("form");
    form.className = "workspace-form workspace-job-apply-form";
    form.dataset.listingId = String(job.id);
    const coverLetterLabel = document.createElement("label");
    coverLetterLabel.append(document.createTextNode("Cover letter"));
    const coverLetter = document.createElement("input");
    coverLetter.name = "cover_letter";
    coverLetter.type = "file";
    coverLetter.accept = ".pdf,.doc,.docx";
    coverLetter.required = true;
    coverLetterLabel.append(coverLetter);

    const resumeLabel = document.createElement("label");
    resumeLabel.append(document.createTextNode("Resume"));
    const resume = document.createElement("input");
    resume.name = "resume";
    resume.type = "file";
    resume.accept = ".pdf,.doc,.docx";
    resume.required = true;
    resumeLabel.append(resume);

    const submit = document.createElement("button");
    submit.className = "workspace-card-action";
    submit.type = "submit";
    const submitLabel = appendText(
      submit,
      "span",
      "workspace-action-label",
      "Submit application",
    );
    submit.dataset.defaultLabel = submitLabel.textContent;
    const arrow = appendText(submit, "span", "", "→");
    arrow.setAttribute("aria-hidden", "true");

    const feedback = document.createElement("p");
    feedback.className = "workspace-feedback";
    feedback.setAttribute("role", "status");
    feedback.setAttribute("aria-live", "polite");
    feedback.hidden = true;

    const uploadNote = document.createElement("p");
    uploadNote.className = "workspace-card-note";
    uploadNote.textContent = "PDF, DOC, or DOCX files, up to 10 MB each.";
    form.append(coverLetterLabel, resumeLabel, uploadNote, submit, feedback);
    form.addEventListener("submit", (event) => submitApplication(event, form, feedback));
    details.append(form);
    return details;
  }

  function renderJob(job) {
    const article = document.createElement("article");
    article.className = "workspace-job";
    const heading = document.createElement("div");
    heading.className = "workspace-job-header";
    const identity = document.createElement("div");
    identity.className = "workspace-job-identity";
    const company = typeof job.company === "string" ? job.company : "";
    identity.append(createCompanyMark(company));
    const jobHeading = document.createElement("div");
    jobHeading.className = "workspace-job-heading";
    const title = document.createElement("h3");
    title.textContent = job.title;
    jobHeading.append(title);
    appendText(jobHeading, "p", "workspace-job-company", company);
    identity.append(jobHeading);
    const applyModeLabel =
      job.apply_mode === "collect"
        ? "On-platform"
        : job.apply_mode === "external"
          ? "External link"
          : "Apply mode unavailable";
    appendText(heading, "span", "workspace-apply-mode", applyModeLabel);
    heading.prepend(identity);
    article.append(heading);
    const metadata = document.createElement("div");
    metadata.className = "workspace-job-meta";
    metadata.setAttribute("aria-label", "Job information");
    if (typeof job.location === "string" && job.location.trim()) {
      appendText(metadata, "span", "workspace-job-meta-item", job.location.trim());
    }
    if (typeof job.employment_type === "string" && job.employment_type.trim()) {
      appendText(metadata, "span", "workspace-job-meta-item", job.employment_type.trim());
    }
    appendText(
      metadata,
      "span",
      "workspace-job-meta-item",
      `Target closing date ${job.deadline}`,
    );
    article.append(metadata);
    appendText(article, "p", "workspace-job-description", job.description);

    if (!isEligible) {
      appendText(
        article,
        "p",
        "workspace-card-note",
        "Only DCIT programme graduates are currently eligible to apply.",
      );
    } else if (job.apply_mode === "collect") {
      article.append(createApplyForm(job));
    } else if (job.apply_mode === "external") {
      const safeUrl = getSafeExternalUrl(job.external_url);
      if (safeUrl) {
        addActionLink(article, "Apply on external site", safeUrl);
        appendText(
          article,
          "p",
          "workspace-card-note",
          "Your application is completed off-platform and is not submitted to HireBoard.",
        );
      } else {
        appendText(
          article,
          "p",
          "workspace-card-note",
          "The employer has not provided a valid external application link.",
        );
      }
    }
    return article;
  }

  function getSafeExternalUrl(value) {
    if (typeof value !== "string") return null;
    try {
      const url = new URL(value);
      return url.protocol === "http:" || url.protocol === "https:" ? url.href : null;
    } catch {
      return null;
    }
  }

  function renderJobs(jobs) {
    jobListings.replaceChildren();
    currentJobs.clear();
    for (const job of jobs) {
      if (!Number.isSafeInteger(job.id)) {
        throw new Error("The server returned a job with an invalid ID.");
      }
      currentJobs.set(job.id, job);
      jobListings.append(renderJob(job));
    }
    renderApplications();
    if (jobs.length === 0) {
      appendText(
        jobListings,
        "p",
        "workspace-job-deadline",
        "There are no published opportunities open for applications right now.",
      );
    }
  }

  function renderApplications() {
    myApplications.replaceChildren();
    if (applicationRows === null) return;
    if (applicationRows.length === 0) {
      appendText(
        myApplications,
        "p",
        "workspace-job-deadline",
        "You have not submitted any on-platform applications yet.",
      );
      return;
    }

    for (const application of applicationRows) {
      const row = document.createElement("article");
      row.className = "workspace-application-row";
      const details = document.createElement("div");
      const listing = currentJobs.get(application.listing_id);
      appendText(
        details,
        "h3",
        "",
        listing ? listing.title : `Listing #${application.listing_id}`,
      );
      appendText(details, "p", "", `Application #${application.id}`);
      for (const attachment of application.documents || []) {
        const link = document.createElement("a");
        link.className = "workspace-attachment-link";
        link.href = attachment.url;
        link.download = "";
        link.textContent = `Download ${attachment.filename}`;
        details.append(link);
      }
      const statusBadge = appendText(
        row,
        "span",
        "workspace-status-badge",
        application.status,
      );
      statusBadge.dataset.status = application.status;
      row.prepend(details);
      myApplications.append(row);
    }
  }

  async function loadJobs() {
    clearFeedback(jobsFeedback);
    jobListings.replaceChildren();
    currentJobs.clear();
    renderApplications();
    setButtonBusy(refreshJobsButton, "Refreshing…", true);
    try {
      const result = await apiRequest("/api/jobs");
      if (!Array.isArray(result.jobs)) {
        throw new Error("The server returned an invalid job list.");
      }
      renderJobs(result.jobs);
      showFeedback(
        jobsFeedback,
        `${result.jobs.length} published opportunit${result.jobs.length === 1 ? "y" : "ies"} available.`,
      );
    } catch (error) {
      showFeedback(
        jobsFeedback,
        error instanceof Error ? error.message : "Could not load opportunities.",
        true,
      );
    } finally {
      setButtonBusy(refreshJobsButton, "Refreshing…", false);
    }
  }

  async function loadApplications() {
    clearFeedback(applicationsFeedback);
    applicationRows = null;
    renderApplications();
    setButtonBusy(refreshApplicationsButton, "Refreshing…", true);
    try {
      const result = await apiRequest("/api/graduates/applications");
      if (!Array.isArray(result.applications)) {
        throw new Error("The server returned an invalid application list.");
      }
      applicationRows = result.applications;
      renderApplications();
      showFeedback(
        applicationsFeedback,
        `${applicationRows.length} application${applicationRows.length === 1 ? "" : "s"} found.`,
      );
    } catch (error) {
      showFeedback(
        applicationsFeedback,
        error instanceof Error ? error.message : "Could not load application statuses.",
        true,
      );
    } finally {
      setButtonBusy(refreshApplicationsButton, "Refreshing…", false);
    }
  }

  async function submitApplication(event, form, feedback) {
    event.preventDefault();
    if (!form.reportValidity()) return;

    clearFeedback(feedback);
    const formData = new FormData(form);
    for (const name of ["cover_letter", "resume"]) {
      const file = formData.get(name);
      if (!(file instanceof File) || !acceptedApplicationFile.test(file.name)) {
        showFeedback(
          feedback,
          "Choose a PDF, DOC, or DOCX file for both your cover letter and resume.",
          true,
        );
        return;
      }
      if (file.size > maxApplicationFileSize) {
        showFeedback(feedback, "Each application file must be 10 MB or smaller.", true);
        return;
      }
    }
    formData.set("listing_id", form.dataset.listingId);
    const submitButton = form.querySelector('button[type="submit"]');
    setButtonBusy(submitButton, "Submitting…", true);

    try {
      const result = await apiRequest(
        "/api/graduates/applications/upload",
        "POST",
        formData,
      );
      if (!Number.isSafeInteger(result.application_id) || result.status !== "submitted") {
        throw new Error("The server did not confirm the application submission.");
      }
      form.reset();
      showFeedback(
        feedback,
        `Application #${result.application_id} submitted with status submitted.`,
      );
      if (myApplications) await loadApplications();
    } catch (error) {
      showFeedback(
        feedback,
        error instanceof Error ? error.message : "Could not submit the application.",
        true,
      );
    } finally {
      setButtonBusy(submitButton, "Submitting…", false);
    }
  }

  async function subscribe() {
    clearFeedback(subscriptionFeedback);
    setButtonBusy(subscribeButton, "Subscribing…", true);
    let subscribed = false;
    try {
      await apiRequest("/api/graduates/subscribe", "POST", {});
      showFeedback(
        subscriptionFeedback,
        "You are subscribed to notifications for newly published opportunities.",
      );
      subscribed = true;
      subscribeButton.disabled = true;
      subscribeButton.querySelector(".workspace-action-label").textContent = "Subscribed";
    } catch (error) {
      showFeedback(
        subscriptionFeedback,
        error instanceof Error ? error.message : "Could not subscribe.",
        true,
      );
    } finally {
      if (!subscribed) {
        setButtonBusy(subscribeButton, "Subscribing…", false);
      }
    }
  }

  if (workspace) {
    refreshJobsButton.addEventListener("click", loadJobs);
    refreshApplicationsButton.addEventListener("click", loadApplications);
    if (subscribeButton) subscribeButton.addEventListener("click", subscribe);

    loadJobs();
    loadApplications();
  } else {
    for (const form of jobsHome.querySelectorAll(".workspace-job-apply-form")) {
      const feedback = form.querySelector(".workspace-feedback");
      form.addEventListener("submit", (event) =>
        submitApplication(event, form, feedback),
      );
    }

    for (const action of jobsHome.querySelectorAll(".workspace-home-external")) {
      const safeUrl = getSafeExternalUrl(action.dataset.externalUrl);
      if (safeUrl) {
        addActionLink(action, "Apply on external site", safeUrl);
      } else {
        appendText(
          action,
          "p",
          "workspace-card-note",
          "The employer has not provided a valid external application link.",
        );
      }
    }
  }
})();
