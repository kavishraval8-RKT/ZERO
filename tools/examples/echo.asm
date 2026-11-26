; Wait for a byte on UART_RX, echo it on UART_TX, and mirror it over SPI
wait_rx:
    LD   R1, [UART_RX_STAT]
    JZ   wait_rx
    LD   R2, [UART_RX]
    ST   R2, [UART_TX]

    ; Send the same byte over SPI
    LDI  R3, 0
    ST   R3, [SPI_CTRL]      ; CS_N = 0
    ST   R2, [SPI_DATA]      ; Trigger SPI transfer
    HLT