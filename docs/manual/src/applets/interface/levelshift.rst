``levelshift``
==============

Each channel drives one or more outputs from a single input using a combinational FPGA path. This can translate logic levels between Glasgow I/O banks or fan a signal out to multiple pins, including onboard LEDs. The outputs are push-pull. This applet does not provide bidirectional or open-drain translation. Connect a common ground and connect the outputs only to inputs on the attached hardware.

Write each channel as ``OUT=IN`` or ``OUT=OUT=IN``, with the input on the right. Each input and output must be a single pin. For example, ``A0=A1=B0`` drives both A0 and A1 with the signal sensed on B0.

Append ``#`` to an output pin to invert it. Inputs cannot be inverted. Append ``,H`` to the input to enable a pull-up to the bank supply or ``,L`` to enable a pull-down to ground. Omit the suffix to leave the pull unchanged.

Add ``@VOLTS`` after a pin to request that voltage for its entire I/O bank. For example, ``@1.8`` sets a fixed voltage and ``@SA`` follows the voltage on port A's sense input. You need to specify the voltage only once per bank. Conflicting pin-associated voltage requests for the same bank are rejected, including requests from different applets in the same assembly. A bank with no voltage request is left unchanged. LEDs have no configurable I/O supply.

In this example, the first channel senses ``B1`` at 3.3 V with a pull-up, drives ``A1`` at 1.8 V, and drives ``LED0`` from the inverted signal. A second channel senses ``A3`` and drives ``B3`` and the inverted output ``LED2#`` using the same bank voltages.

.. code-block:: console

    $ glasgow run levelshift 'LED0#=A1@1.8=B1@3.3,H' 'LED2#=B3=A3,H'

The command exits after configuration. The FPGA continues routing while the levelshift bitstream remains loaded and the I/O banks are powered.

CLI reference
-------------

.. _applet.interface.levelshift:

.. autoprogram:: glasgow.applet.interface.levelshift:LevelShiftApplet._get_argparser_for_sphinx("levelshift")
    :prog: glasgow run levelshift
