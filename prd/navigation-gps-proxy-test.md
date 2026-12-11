# Navigation GPS Proxy Test Logic

Temporary test-only logic for validating navigation when the physical device is outside the Park Town layout.

## Purpose

The proxy replaces the real GPS coordinate shown on the map, while preserving the real GPS movement delta:

1. The first accepted GPS sample is treated as real-world origin `(X, Y)`.
2. A reproducible random road position `(A, B)` is selected from the generated road graph.
3. The map position becomes:

```text
proxy latitude  = A + (current latitude  - X)
proxy longitude = B + (current longitude - Y)
```

Example: if the real position moves from `(X, Y)` to `(X + 0.00002, Y + 0.00003)`, the displayed pointer moves from `(A, B)` to `(A + 0.00002, B + 0.00003)`.

The proxy is not used for heading. Device gyroscope/compass heading is passed directly to the map pointer and facing cone without smoothing in debug mode.

## Enable

Open the Agent Map with both test parameters:

```text
https://<server-host>/team?debugProxy=1&proxySeed=<repeatable-name>
```

For example:

```text
https://192.168.1.64:5000/team?debugProxy=1&proxySeed=park-town-test
```

- `debugProxy=1` enables coordinate mirroring.
- `proxySeed=<value>` makes the random first road position reproducible. Omit it to use a time-based seed.

## Test Steps

1. Open the URL on a HTTPS local-server origin that the mobile browser trusts.
2. Select a plot and tap **Navigate to** or tap **Locate Me**.
3. Approve location and gyroscope/orientation access.
4. Confirm a toast reports the selected test road coordinate.
5. Move the real test device and confirm the map pointer mirrors its latitude/longitude delta.
6. Rotate the device and confirm the arrow/facing cone follows the raw compass heading.

## Scope

The proxy logic must remain inactive unless `debugProxy=1` is present in the page URL.

Production behavior is restored by opening the normal `/team` URL or removing the test code.

## Removal Before Production

1. Remove these URL/state fields from [preview.html](../assets/preview.html):
   - `debugProxyEnabled`
   - `debugProxySeed`
   - `debugProxyOriginReal`
   - `debugProxyOriginRoad`
2. Remove `seededRandom()` and `createDebugProxyPosition()`.
3. In `acceptGpsPosition()`:
   - Change back to `const coords = position.coords`.
   - Restore the real-coordinate out-of-bounds check.
   - Restore heading smoothing if the production behavior requires it.
4. Remove `enableGyroscopePermission()` if it is not needed for production.
5. Remove `deviceorientationabsolute` listener registration and cleanup.
6. Restore or remove `proxySeed` and `debugProxy` URL handling.
7. Delete this file and run normal HTTPS navigation tests using `/team` without debug parameters.

## Important

This is a test aid only. It does not verify real location accuracy, device compass calibration, or physical distance. It mirrors the coordinate delta exactly and should never be enabled in production.
