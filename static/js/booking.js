// Movie Magic - Interactive Theatre, Showtime & Cinema Seat Selection

document.addEventListener("DOMContentLoaded", () => {
  const configEl = document.getElementById("bookingConfigData");
  if (!configEl) return;

  const showsData = JSON.parse(configEl.getAttribute("data-shows") || "[]");
  let activeShowId = configEl.getAttribute("data-active-show-id");
  let ticketPrice = parseInt(configEl.getAttribute("data-ticket-price") || "200", 10);

  let selectedTheatreId = configEl.getAttribute("data-active-theatre-id");
  let selectedDate = configEl.getAttribute("data-active-date");
  const selectedSeats = new Set();

  const theatreCards = document.querySelectorAll(".theatre-select-card");
  const datePillsContainer = document.getElementById("datePillsContainer");
  const timePillsContainer = document.getElementById("timePillsContainer");
  const seatButtons = document.querySelectorAll(".seat-btn");

  const summaryTheatreEl = document.getElementById("summaryTheatre");
  const summaryDateEl = document.getElementById("summaryDate");
  const summaryTimeEl = document.getElementById("summaryTime");
  const summaryPriceEl = document.getElementById("summaryTicketPrice");
  const summaryCountEl = document.getElementById("summaryCount");
  const summaryTotalEl = document.getElementById("summaryTotal");
  const summarySeatsWrap = document.getElementById("summarySeatsWrap");
  const hiddenShowIdInput = document.getElementById("formShowId");
  const hiddenSeatsInput = document.getElementById("formSelectedSeats");
  const proceedBtn = document.getElementById("proceedBookingBtn");

  function refreshSummary() {
    const sortedSeats = Array.from(selectedSeats).sort();
    const count = sortedSeats.length;
    const total = count * ticketPrice;

    if (summaryCountEl) summaryCountEl.textContent = count;
    if (summaryTotalEl) summaryTotalEl.textContent = `₹${total}`;
    if (summaryPriceEl) summaryPriceEl.textContent = `₹${ticketPrice}`;
    if (hiddenShowIdInput) hiddenShowIdInput.value = activeShowId;
    if (hiddenSeatsInput) hiddenSeatsInput.value = sortedSeats.join(",");
    if (proceedBtn) proceedBtn.disabled = count === 0;

    if (summarySeatsWrap) {
      summarySeatsWrap.innerHTML = "";
      if (count === 0) {
        summarySeatsWrap.innerHTML = '<span class="text-muted">No seats selected yet</span>';
      } else {
        sortedSeats.forEach((seatId) => {
          const span = document.createElement("span");
          span.className = "seat-tag";
          span.textContent = seatId;
          summarySeatsWrap.appendChild(span);
        });
      }
    }
  }

  function applySeatMap(seatMap) {
    selectedSeats.clear();
    seatButtons.forEach((btn) => {
      const seatId = btn.getAttribute("data-seat-id");
      const status = seatMap[seatId] || "available";
      btn.classList.remove("available", "booked", "selected");
      if (status === "booked") {
        btn.classList.add("booked");
        btn.disabled = true;
      } else {
        btn.classList.add("available");
        btn.disabled = false;
      }
    });
    refreshSummary();
  }

  async function loadShowSeats(showId) {
    activeShowId = showId;
    const matchedShow = showsData.find((s) => s.show_id === showId);
    if (matchedShow) {
      ticketPrice = parseInt(matchedShow.price || 200, 10);
      if (summaryTheatreEl) summaryTheatreEl.textContent = matchedShow.theatre_name;
      if (summaryDateEl) summaryDateEl.textContent = matchedShow.show_date;
      if (summaryTimeEl) summaryTimeEl.textContent = matchedShow.show_time;
    }

    try {
      const res = await fetch(`/api/seats/${encodeURIComponent(showId)}`);
      if (!res.ok) return;
      const data = await res.json();
      if (data && data.seats) {
        applySeatMap(data.seats);
      }
    } catch (err) {
      console.error("Failed to fetch live seat status:", err);
    }
  }

  function renderDatesAndTimes() {
    const theatreShows = showsData.filter((s) => s.theatre_id === selectedTheatreId);
    const availableDates = [...new Set(theatreShows.map((s) => s.show_date))].sort();

    if (!availableDates.includes(selectedDate) && availableDates.length > 0) {
      selectedDate = availableDates[0];
    }

    if (datePillsContainer) {
      datePillsContainer.innerHTML = "";
      availableDates.forEach((d) => {
        const btn = document.createElement("button");
        btn.type = "button";
        btn.className = `pill-btn ${d === selectedDate ? "active" : ""}`;
        btn.textContent = d;
        btn.addEventListener("click", () => {
          selectedDate = d;
          renderDatesAndTimes();
        });
        datePillsContainer.appendChild(btn);
      });
    }

    const dayShows = theatreShows.filter((s) => s.show_date === selectedDate);
    if (!dayShows.some((s) => s.show_id === activeShowId) && dayShows.length > 0) {
      activeShowId = dayShows[0].show_id;
    }

    if (timePillsContainer) {
      timePillsContainer.innerHTML = "";
      dayShows.forEach((sh) => {
        const btn = document.createElement("button");
        btn.type = "button";
        btn.className = `pill-btn ${sh.show_id === activeShowId ? "active" : ""}`;
        btn.textContent = `${sh.show_time} · ₹${sh.price}`;
        btn.addEventListener("click", () => {
          activeShowId = sh.show_id;
          timePillsContainer.querySelectorAll(".pill-btn").forEach((b) => b.classList.remove("active"));
          btn.classList.add("active");
          loadShowSeats(sh.show_id);
        });
        timePillsContainer.appendChild(btn);
      });
    }

    if (activeShowId) {
      loadShowSeats(activeShowId);
    }
  }

  // Theatre card selection
  theatreCards.forEach((card) => {
    card.addEventListener("click", () => {
      theatreCards.forEach((c) => c.classList.remove("active"));
      card.classList.add("active");
      selectedTheatreId = card.getAttribute("data-theatre-id");
      renderDatesAndTimes();
    });
  });

  // Seat click handler
  seatButtons.forEach((btn) => {
    btn.addEventListener("click", () => {
      if (btn.classList.contains("booked") || btn.disabled) return;
      const seatId = btn.getAttribute("data-seat-id");
      if (selectedSeats.has(seatId)) {
        selectedSeats.delete(seatId);
        btn.classList.remove("selected");
        btn.classList.add("available");
      } else {
        selectedSeats.add(seatId);
        btn.classList.remove("available");
        btn.classList.add("selected");
      }
      refreshSummary();
    });
  });

  // Initial sync for Date/Time pills (keeps server-rendered seat map if matching activeShowId)
  renderDatesAndTimes();
});
