// The server's caps on free text (labeler.app's LINE_MAX and NOTE_MAX: longer text is
// refused with a 422), mirrored as the inputs' maxlength so the screen never sends text
// the server would refuse. The maintainer may change them: change both places together.
// Counted in characters; every Armenian letter is one UTF-16 unit, as maxlength counts.
export const LINE_MAX = 400; // a line's text: label, practice, a decision, a report, a typo's
export const NOTE_MAX = 2000; // the admin page's notes: trust, a typo verdict
