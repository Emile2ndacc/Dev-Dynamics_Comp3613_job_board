(() => {
  const home = document.querySelector("#jobs-home");
  if (!home) return;

  const form = home.querySelector("#jobs-filter-form");
  const search = home.querySelector("#jobs-search");
  const applicationFilter = home.querySelector("#jobs-application-filter");
  const resultCount = home.querySelector("#jobs-result-count");
  const resultLabel = home.querySelector("#jobs-result-label");
  const resultNote = home.querySelector("#jobs-result-note");
  if (
    !form ||
    !search ||
    !applicationFilter ||
    !resultCount ||
    !resultLabel ||
    !resultNote
  ) {
    return;
  }

  const listings = Array.from(home.querySelectorAll(".workspace-job"));
  const listingContainer = home.querySelector(".workspace-jobs");
  const noResults = home.querySelector("#jobs-no-results");

  function updateResults() {
    const query = search.value.trim().toLocaleLowerCase();
    const applicationMethod = applicationFilter.value;
    let visibleCount = 0;

    listings.forEach((listing) => {
      const matchesQuery = (listing.dataset.search || "").includes(query);
      const matchesMethod =
        applicationMethod === "all" ||
        listing.dataset.applyMode === applicationMethod;
      const isVisible = matchesQuery && matchesMethod;
      listing.hidden = !isVisible;
      if (isVisible) visibleCount += 1;
    });

    if (listingContainer) listingContainer.hidden = visibleCount === 0;
    if (noResults) noResults.hidden = visibleCount !== 0 || listings.length === 0;
    resultCount.textContent = String(visibleCount);

    const filtersActive = query.length > 0 || applicationMethod !== "all";
    resultLabel.textContent = filtersActive ? "Matching" : "Available";
    resultNote.textContent = visibleCount === 1 ? "Job" : "Jobs";
  }

  form.addEventListener("input", updateResults);
  form.addEventListener("change", updateResults);
  form.addEventListener("reset", () => window.setTimeout(updateResults, 0));
  form.addEventListener("submit", (event) => event.preventDefault());
  updateResults();
})();
