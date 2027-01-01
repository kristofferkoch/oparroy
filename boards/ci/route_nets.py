"""Signal sets shared by copper cleanup and return-path checks."""

# Include both ends of the chain and all twelve inter-stage links.
SCAN_NETS = frozenset(
    {
        "srclk",
        "commit",
        "oe_n",
        "sdo",
        "sdi",
        *(f"PLANE/chain_t{i}" for i in range(8)),
        *(f"PLANE/chain_aux{i}" for i in range(3)),
        "PLANE/chain_obs0",
    }
)
# OBS0 drives SDI in the centre-band order, so OBS1 names the other link.
X035_SCAN_NETS = (SCAN_NETS - {"PLANE/chain_obs0"}) | {"PLANE/chain_obs1"}
SUPERVISOR_NETS = frozenset(
    {
        "USB_DP",
        "USB_DM",
        "SUP/usb_dp_r",
        "SUP/usb_dm_r",
        "SUP/xin",
        "SUP/xout",
        "SUP/xosc",
        *(f"SUP/qspi_{line}" for line in ("ss", "sclk", "sd0", "sd1", "sd2", "sd3")),
    }
)
ADC_NETS = frozenset(
    {"T6/F8_sclk", "T6/F8_sdata", "T6/F8_cs", "T6/F8_adc_in", "T6/F8_imeas"}
)
