(() => {
  const pendingFeedback = document.querySelector("#pending-feedback");
  const pendingListings = document.querySelector("#pending-listings");
  if (!pendingListings) return;

  const refreshPendingButton = document.querySelector("#refresh-pending");
  const pendingLimit = pendingListings.dataset.pendingLimit;
  const exportForm = document.querySelector("#export-form");
  const exportFeedback = document.querySelector("#export-feedback");
  const exportOutput = document.querySelector("#export-output");
  const downloadExport = document.querySelector("#download-export");
  let exportObjectUrl = null;

  function showFeedback(element, message, isError = false) {
    element.textContent = message;
    element.hidden = false;
    element.classList.toggle("is-error", isError);
    element.setAttribute("role", isError ? "alert" : "status");
    element.setAttribute("aria-live", isError ? "assertive" : "polite");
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

  function appendText(parent, tagName, className, value) {
    const element = document.createElement(tagName);
    if (className) element.className = className;
    element.textContent = value;
    parent.append(element);
    return element;
  }

  function createPendingListing(listing) {
    const card = document.createElement("article");
    card.className = "workspace-job";

    const header = document.createElement("div");
    header.className = "workspace-job-header";
    appendText(header, "h3", "", listing.title);
    appendText(header, "span", "workspace-apply-mode", `Listing #${listing.id}`);
    card.append(header);
    appendText(card, "p", "workspace-job-company", listing.company);
    appendText(card, "p", "workspace-job-description", listing.description);
    appendText(card, "p", "workspace-job-deadline", `Apply by ${listing.deadline}`);
    appendText(
      card,
      "p",
      "workspace-job-deadline",
      listing.apply_mode === "external" ? "External application" : "On-platform application",
    );

    const publishButton = document.createElement("button");
    publishButton.className = "workspace-card-action";
    publishButton.type = "button";
    const label = appendText(
      publishButton,
      "span",
      "workspace-action-label",
      "Publish & notify",
    );
    publishButton.dataset.defaultLabel = label.textContent;
    const arrow = appendText(publishButton, "span", "", "→");
    arrow.setAttribute("aria-hidden", "true");
    publishButton.addEventListener("click", () => publishListing(listing.id, publishButton));
    card.append(publishButton);
    return card;
  }

  async function loadPending() {
    pendingListings.replaceChildren();
    showFeedback(pendingFeedback, "Loading pending listings…");
    setButtonBusy(refreshPendingButton, "Loading…", true);
    try {
      const endpoint =
        pendingLimit === "all"
          ? "/api/admin/listings/pending"
          : `/api/admin/listings/pending?limit=${encodeURIComponent(pendingLimit || "3")}`;
      const result = await apiRequest(endpoint);
      if (
        !Array.isArray(result.listings) ||
        result.listings.some(
          (listing) =>
            !Number.isSafeInteger(listing.id) ||
            typeof listing.title !== "string" ||
            typeof listing.company !== "string" ||
            typeof listing.description !== "string",
        )
      ) {
        throw new Error("The server returned an invalid pending-listing list.");
      }

      pendingListings.replaceChildren();
      if (result.listings.length === 0) {
        appendText(
          pendingListings,
          "p",
          "workspace-job-deadline",
          "There are no pending listings to review.",
        );
      } else {
        for (const listing of result.listings) {
          pendingListings.append(createPendingListing(listing));
        }
      }
      const countMessage =
        pendingLimit === "all" || result.listings.length < 3
          ? `${result.listings.length} pending listing${result.listings.length === 1 ? "" : "s"}.`
          : "Showing the 3 most recent pending listings.";
      showFeedback(
        pendingFeedback,
        countMessage,
      );
      return true;
    } catch (error) {
      showFeedback(
        pendingFeedback,
        error instanceof Error ? error.message : "Could not load pending listings.",
        true,
      );
      return false;
    } finally {
      setButtonBusy(refreshPendingButton, "Loading…", false);
    }
  }

  async function publishListing(listingId, button) {
    setButtonBusy(button, "Publishing…", true);
    try {
      const result = await apiRequest(
        `/api/admin/listings/${encodeURIComponent(listingId)}/publish`,
        "POST",
        {},
      );
      const refreshed = await loadPending();
      if (!refreshed) {
        const refreshError = pendingFeedback.textContent;
        showFeedback(
          pendingFeedback,
          `Listing #${listingId} was published, but the pending list could not refresh. ${refreshError}`,
          true,
        );
        return;
      }
      if (result.notified === true) {
        showFeedback(
          pendingFeedback,
          `Listing #${listingId} published. ${result.count} subscriber${result.count === 1 ? "" : "s"} notified.`,
        );
      } else {
        showFeedback(
          pendingFeedback,
          `Listing #${listingId} was published, but subscriber notifications did not complete.`,
          true,
        );
      }
    } catch (error) {
      showFeedback(
        pendingFeedback,
        error instanceof Error ? error.message : "Could not publish the listing.",
        true,
      );
    } finally {
      setButtonBusy(button, "Publishing…", false);
    }
  }

  if (exportForm) {
    function clearExport() {
      exportOutput.textContent = "";
      exportOutput.hidden = true;
      downloadExport.hidden = true;
      downloadExport.removeAttribute("href");
      if (exportObjectUrl) {
        URL.revokeObjectURL(exportObjectUrl);
        exportObjectUrl = null;
      }
    }

    exportForm.addEventListener("submit", async (event) => {
      event.preventDefault();
      if (!exportForm.reportValidity()) return;

      const listingId = Number(new FormData(exportForm).get("listing_id"));
      if (!Number.isSafeInteger(listingId) || listingId < 1) {
        showFeedback(exportFeedback, "Enter a valid listing ID.", true);
        return;
      }

      clearExport();
      exportFeedback.hidden = true;
      const submitButton = exportForm.querySelector('button[type="submit"]');
      setButtonBusy(submitButton, "Exporting…", true);
      try {
        const result = await apiRequest(`/api/admin/listings/${listingId}/export`);
        if (result.format !== "json" || !Array.isArray(result.package)) {
          throw new Error("The server returned an invalid applicant package.");
        }

        const json = JSON.stringify(result.package, null, 2);
        exportOutput.textContent = json;
        exportOutput.hidden = false;
        exportObjectUrl = URL.createObjectURL(
          new Blob([json], { type: "application/json" }),
        );
        downloadExport.href = exportObjectUrl;
        downloadExport.download = `applicant-package-listing-${listingId}.json`;
        downloadExport.hidden = false;
        showFeedback(
          exportFeedback,
          `${result.package.length} applicant${result.package.length === 1 ? "" : "s"} exported for listing #${listingId}.`,
        );
      } catch (error) {
        showFeedback(
          exportFeedback,
          error instanceof Error ? error.message : "Could not export applicants.",
          true,
        );
      } finally {
        setButtonBusy(submitButton, "Exporting…", false);
      }
    });

    window.addEventListener("pagehide", () => {
      if (exportObjectUrl) URL.revokeObjectURL(exportObjectUrl);
    });
  }

  if (refreshPendingButton) {
    refreshPendingButton.addEventListener("click", loadPending);
  }

  loadPending();
})();
