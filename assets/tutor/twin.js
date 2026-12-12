// Optional teacher-twin 3D head for office hours (twin/ folder of this repository; see twin/README.md).
// When the site is opened from this computer (localhost) and the twin server is running, the professor portrait is
// replaced by a talking 3D head: answers from the tutor chat and the "Listen" buttons are spoken by the head.
// Without the server nothing changes (portrait + browser speech). On the public site the twin is never loaded.
// Server: http://127.0.0.1:8000 by default; ?twin=http://127.0.0.1:<port> picks another local port (remembered in
// localStorage) and ?twin=off turns the twin off. Only localhost / 127.0.0.1 servers are accepted, so a link cannot
// make the page load code from another site.
const LOCAL_HOSTS = ["localhost", "127.0.0.1"];
const DEFAULT_SERVER = "http://127.0.0.1:8000";

function localServer(value) {
  if (value === "off") return value;
  try {
    const url = new URL(value);
    return url.protocol === "http:" && LOCAL_HOSTS.includes(url.hostname) ? url.origin : null;
  } catch {
    return null;
  }
}

if (LOCAL_HOSTS.includes(location.hostname)) {
  const requested = new URLSearchParams(location.search).get("twin");
  let server = requested ? localServer(requested) : null;
  try {
    if (server) localStorage.setItem("teachreach-twin", server);
    else server = localServer(localStorage.getItem("teachreach-twin") || "");
  } catch { /* storage blocked: use the default below */ }
  server = server || DEFAULT_SERVER;

  if (server !== "off") {
    try {
      const twin = await import(server + "/embed/teachreach-twin.js");
      await twin.mount();
    } catch (err) {
      console.info("Teacher twin not available; keeping the portrait.", err?.message || err);
    }
  }
}
