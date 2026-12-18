// Movie Magic - Global UI Scripts

document.addEventListener("DOMContentLoaded", () => {
  // Mobile Navigation Toggle
  const navToggle = document.getElementById("navToggle");
  const navCollapse = document.getElementById("navCollapse");
  if (navToggle && navCollapse) {
    navToggle.addEventListener("click", () => {
      navCollapse.classList.toggle("open");
    });
  }

  // Auto-dismiss flash notifications after 6 seconds
  const flashAlerts = document.querySelectorAll(".flash-alert");
  flashAlerts.forEach((alertEl) => {
    const closeBtn = alertEl.querySelector(".flash-close");
    if (closeBtn) {
      closeBtn.addEventListener("click", () => alertEl.remove());
    }
    setTimeout(() => {
      alertEl.style.opacity = "0";
      alertEl.style.transform = "translateX(20px)";
      setTimeout(() => alertEl.remove(), 300);
    }, 6500);
  });

  // Registration Form Client-side Validation
  const registerForm = document.getElementById("registerForm");
  if (registerForm) {
    registerForm.addEventListener("submit", (e) => {
      const pw = document.getElementById("password").value;
      const cpw = document.getElementById("confirm_password").value;
      if (pw.length < 6) {
        e.preventDefault();
        alert("Password must be at least 6 characters long.");
        return;
      }
      if (pw !== cpw) {
        e.preventDefault();
        alert("Password and Confirm Password do not match.");
      }
    });
  }

  // Admin Tabs
  const tabBtns = document.querySelectorAll("[data-admin-tab]");
  const tabPanels = document.querySelectorAll("[data-admin-panel]");
  if (tabBtns.length > 0) {
    tabBtns.forEach((btn) => {
      btn.addEventListener("click", () => {
        const target = btn.getAttribute("data-admin-tab");
        tabBtns.forEach((b) => b.classList.remove("active"));
        tabPanels.forEach((p) => p.classList.remove("active"));
        btn.classList.add("active");
        const panel = document.querySelector(`[data-admin-panel="${target}"]`);
        if (panel) panel.classList.add("active");
      });
    });
  }
});

// Admin Edit Movie Modal Helpers
function openEditMovieModal(movie) {
  const modal = document.getElementById("editMovieModal");
  const form = document.getElementById("editMovieForm");
  if (!modal || !form) return;

  form.action = `/admin/movies/edit/${movie.movie_id}`;
  document.getElementById("edit_title").value = movie.title || "";
  document.getElementById("edit_genre").value = movie.genre || "";
  document.getElementById("edit_language").value = movie.language || "";
  document.getElementById("edit_duration").value = movie.duration || "";
  document.getElementById("edit_rating").value = movie.rating || "";
  document.getElementById("edit_category").value = movie.category || "now_showing";
  document.getElementById("edit_release_date").value = movie.release_date || "";
  document.getElementById("edit_poster").value = movie.poster || "";
  document.getElementById("edit_cast").value = movie.cast || "";
  document.getElementById("edit_description").value = movie.description || "";
  document.getElementById("edit_is_featured").checked = Boolean(movie.is_featured);

  modal.classList.add("open");
}

function closeEditMovieModal() {
  const modal = document.getElementById("editMovieModal");
  if (modal) modal.classList.remove("open");
}
