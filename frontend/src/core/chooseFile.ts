/** Let the user choose a file on their computer. `accept` lists endings and kinds. */
export function chooseFile(accept: string): Promise<File | null> {
  return new Promise((resolve) => {
    const input = document.createElement("input");
    input.type = "file";
    input.accept = accept;
    // data-agent: caller
    input.addEventListener("change", () => resolve(input.files?.[0] ?? null));
    // data-agent: caller
    input.addEventListener("cancel", () => resolve(null));
    input.click();
  });
}
