import assert from "node:assert/strict";
import test from "node:test";
import { checkRemoteUrl, DEFAULT_REMOTE_URL, DEFAULT_VPS, failureKind, parseArgs, tunnelTarget } from "../../../scripts/run-remote.mjs";

test("the backend must be HTTPS, except this computer", () => {
  assert.equal(checkRemoteUrl(DEFAULT_REMOTE_URL), DEFAULT_REMOTE_URL);
  assert.equal(checkRemoteUrl(" https://mula.example.com/ "), "https://mula.example.com");
  assert.equal(checkRemoteUrl("https://mula.example.com:8443"), "https://mula.example.com:8443");
  assert.equal(checkRemoteUrl("http://127.0.0.1:8000"), "http://127.0.0.1:8000");
  for (const bad of ["http://mula.example.com", "https://mula.example.com/api", "https://user@host", "ftp://x", "https://", "mula.example.com"]) {
    assert.throws(() => checkRemoteUrl(bad), /must be https/, bad);
  }
});

test("only --no-open and --help are accepted", () => {
  assert.deepEqual(parseArgs([]), { open: true, help: false });
  assert.deepEqual(parseArgs(["--no-open"]), { open: false, help: false });
  assert.equal(parseArgs(["-h"]).help, true);
  assert.throws(() => parseArgs(["--bogus"]), /unknown option/);
});

test("a certificate the computer doesn't trust means the network intercepts HTTPS", () => {
  for (const code of ["SELF_SIGNED_CERT_IN_CHAIN", "UNABLE_TO_VERIFY_LEAF_SIGNATURE", "ERR_TLS_CERT_ALTNAME_INVALID"]) {
    assert.equal(failureKind({ cause: { code } }), "certificate", code);
  }
  for (const error of [{ cause: { code: "ENOTFOUND" } }, { cause: { code: "ECONNREFUSED" } }, { name: "TimeoutError" }, undefined]) {
    assert.equal(failureKind(error), "unreachable");
  }
});

test("the SSH fallback knows the default VPS, and needs MULA_VPS for any other backend", () => {
  assert.deepEqual(tunnelTarget({}, DEFAULT_REMOTE_URL, "/home/me"), { target: DEFAULT_VPS, key: "/home/me/.ssh/mula_vps" });
  assert.equal(tunnelTarget({}, "https://mula.example.com", "/home/me"), null);
  assert.deepEqual(tunnelTarget({ MULA_VPS: "root@203.0.113.10", MULA_VPS_KEY: "/keys/vps" }, "https://mula.example.com", "/home/me"),
    { target: "root@203.0.113.10", key: "/keys/vps" });
  for (const bad of ["-oProxyCommand=x", "host", "user@host;rm", "user@"]) {
    assert.throws(() => tunnelTarget({ MULA_VPS: bad }, DEFAULT_REMOTE_URL, "/home/me"), /user@host/, bad);
  }
});
