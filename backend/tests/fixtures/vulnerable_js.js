/**
 * Intentionally vulnerable JavaScript file used as a test fixture.
 * Contains known bugs and security issues. Do NOT run this file.
 */

const crypto = require("crypto");

// --- Bug: loose equality ---
function compare(a, b) {
    return a == b;
}

// --- Bug: var keyword ---
var legacyCounter = 0;

// --- Quality: console.log left in code ---
function processItem(item) {
    console.log("processing", item);
    return item.id;
}

// --- Security: eval on user input ---
function evaluate(expr) {
    return eval(expr);
}

// --- Security: weak hash (SHA-1) ---
function makeHash(data) {
    return crypto.createHash("sha1").update(data).digest("hex");
}

// --- Quality: long function (>50 lines) ---
function longHandler(req) {
    const result = [];
    for (let i = 0; i < 55; i++) {
        if (i % 2 === 0) {
            result.push(i);
        } else if (i % 3 === 0) {
            result.push(i * 2);
        } else {
            result.push(i * 3);
        }
        if (i % 5 === 0) {
            result.push(i * 10);
        }
        if (i % 7 === 0) {
            result.push(i * 7);
        }
        if (i % 11 === 0) {
            result.push(i * 11);
        }
        if (i % 13 === 0) {
            result.push(i * 13);
        }
        if (i % 17 === 0) {
            result.push(i * 17);
        }
        if (i % 19 === 0) {
            result.push(i * 19);
        }
        if (i % 23 === 0) {
            result.push(i * 23);
        }
        if (i % 29 === 0) {
            result.push(i * 29);
        }
        if (i % 31 === 0) {
            result.push(i * 31);
        }
        if (i % 37 === 0) {
            result.push(i * 37);
        }
        if (i % 41 === 0) {
            result.push(i * 41);
        }
        if (i % 43 === 0) {
            result.push(i * 43);
        }
        if (i % 47 === 0) {
            result.push(i * 47);
        }
        if (i % 53 === 0) {
            result.push(i * 53);
        }
        if (i % 59 === 0) {
            result.push(i * 59);
        }
        if (i % 61 === 0) {
            result.push(i * 61);
        }
        if (i % 67 === 0) {
            result.push(i * 67);
        }
        if (i % 71 === 0) {
            result.push(i * 71);
        }
        if (i % 73 === 0) {
            result.push(i * 73);
        }
        if (i % 79 === 0) {
            result.push(i * 79);
        }
    }
    return result;
}

// --- Quality: TODO marker ---
function unfinishedTask() {
    // FIXME: handle null response
    throw new Error("not implemented");
}
