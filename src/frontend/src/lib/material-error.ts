/** A problem with a source whose message is safe to show to the user (bad file, not found, over a limit). */
export class MaterialError extends Error {
  constructor(
    readonly status: number,
    message: string,
  ) {
    super(message);
  }
}
