// Published pages and source archives are listed in the packaged site's manifest.
// A direct checkout ships the reviewer and its local evidence, with a development manifest.
async function showReleaseLinks() {
  const siteRoot = new URL("../", import.meta.url);
  const manifestUrl = new URL("release.json", siteRoot);
  const response = await fetch(manifestUrl);
  if (!response.ok) return;
  const release = await response.json();
  if (
    release.schema_version !== 1 ||
    release.development ||
    typeof release.tag !== "string" ||
    !/^[0-9a-f]{40}$/i.test(release.commit) ||
    !release.files
  )
    return;

  for (const link of document.querySelectorAll("a[data-packaged]")) {
    const target = new URL(link.href);
    const file = target.pathname.slice(siteRoot.pathname.length);
    if (target.origin === siteRoot.origin && Object.hasOwn(release.files, file))
      link.hidden = false;
  }

  const link = document.getElementById("release-link");
  const revision = document.createElement("code");
  revision.textContent = release.commit.slice(0, 12);
  link.href = manifestUrl.href;
  link.title = release.tag + " · Git " + release.commit;
  link.replaceChildren("릴리스 " + release.tag + " · ", revision);
}

showReleaseLinks().catch(() => {
  // Keep the bundled source evidence usable when release metadata is unavailable.
});
