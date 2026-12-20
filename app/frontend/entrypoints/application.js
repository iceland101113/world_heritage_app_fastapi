// Loaded on every page (see backend/app/templates/layout.html).
import '../stylesheets/application.scss';
import 'bootstrap-icons/font/bootstrap-icons.css';
import * as bootstrap from 'bootstrap';

window.bootstrap = bootstrap;

// initialize the page
window.addEventListener('load', () => {
  initPage();
});

function initPage() {
  // initialize popovers
  const popoverTriggerList = [].slice.call(document.querySelectorAll('[data-bs-toggle="popover"]'));
  popoverTriggerList.map((popoverTriggerEl) => new bootstrap.Popover(popoverTriggerEl));
}
