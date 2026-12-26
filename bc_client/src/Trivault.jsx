import { useEffect, useMemo } from "react";
import source from "../trivault.html?raw";

/*
 * The supplied UI is deliberately mounted verbatim.  This preserves every
 * element, colour, font, animation and accessibility attribute while React
 * owns the page entry point.  Its existing interaction code is run after the
 * React mount, with bridge mode enabled so it uses the real API.
 */
function splitDocument(html) {
  const style = html.match(/<style>([\s\S]*?)<\/style>/)?.[1] ?? "";
  const body = html.match(/<body>([\s\S]*?)<script>/)?.[1] ?? "";
  const script = html.match(/<script>([\s\S]*?)<\/script>/)?.[1] ?? "";
  return { style, body, script };
}

export default function Trivault() {
  const documentParts = useMemo(() => splitDocument(source), []);

  useEffect(() => {
    document.documentElement.dataset.bridge = "1";
    const runUi = new Function(documentParts.script);
    runUi();
  }, [documentParts]);

  return (
    <>
      <style>{documentParts.style}</style>
      <div dangerouslySetInnerHTML={{ __html: documentParts.body }} />
    </>
  );
}
