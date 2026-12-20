# PolyOrderbooks 15-minute historical import

Source: PolyOrderbooks (2026), *Polymarket Crypto Up/Down Order Books: 1-Second L2 Depth Across Three Contract Lengths*. [Dataset](https://huggingface.co/datasets/polyorderbooks/polymarket-crypto-updown-orderbooks-l2/tree/e71568052763479136bd1217a22021cef36be187), [DOI](https://doi.org/10.5281/zenodo.22084114), [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).

The importer verifies the pinned file SHA256 and writes a new SQLite research database. The original file is unchanged. The database contains transformed paired snapshots, source attribution, and delayed outcome labels. Install the research extras for DuckDB if needed.

```powershell
curl.exe -L --fail "https://huggingface.co/datasets/polyorderbooks/polymarket-crypto-updown-orderbooks-l2/resolve/e71568052763479136bd1217a22021cef36be187/updown_15m.parquet" -o data/updown_15m.parquet
python -m polyreversal.import_polyorderbooks --file data/updown_15m.parquet --db data/historical-polyorderbooks-15m.sqlite --fee-rate 0.05
```

Rows are paired only at identical capture timestamps. Crossed, malformed, and out-of-window books are excluded. One-sided books are retained when valid. No quotes are forward-filled. The assumed fee rate of 0.05 is a simulation parameter and is not supplied by the dataset. Labels are available only at market end plus 24 hours because actual resolution timestamps are unavailable. No reference prices, trades, queue positions, or actual fills are supplied. Results using this dataset remain simulated.

The pinned import produced 265 markets and 109,273 paired snapshots. It excluded 5,060 invalid or crossed pairs and 5,370 out-of-window timestamp groups.
