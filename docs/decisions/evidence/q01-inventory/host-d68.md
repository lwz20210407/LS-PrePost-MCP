# Q01 inventory and time review

The D68 server ran 20 full and compact result_info calls with native checks disabled.
For each unique file path and profile, every returned data field matched the
reader portion of the corresponding D56 capture. The host manifest hashes
and links to all 50 archived requests are in [the host record](host-d68.json).

The offline audit re-read the five builds’ archived inventory tables and
responses, checked family and sibling hashes, and matched 277,950 live
scalar samples and 20,635 timestamps. All five projectile inventory records
and the unconfirmed time controls retain their original identity limitations.
Seven current host requests remain partial. The current reader was exercised
on the original inputs, including distinct 2,001-state control files for each
build. Native measurements remain attributed to D56. No solver was run.
