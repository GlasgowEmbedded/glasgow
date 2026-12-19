API reference
=============

The Glasgow API allows end users to customize the software for their particular application. The Glasgow CLI is built using the Glasgow API, and the two are decoupled as much as it is feasible.

.. important::

    The API reference is a work in progress. Most modules have not been documented yet.

.. toctree::
    :maxdepth: 2

    main
    applet
    abstract

Glossary
--------

.. glossary::

    device
        The Glasgow Interface Explorer hardware that connects the host computer to the :term:`DUT`.

    DUT
        The device under test, such as a flash memory chip connected to Glasgow.

    interface
        The electrical connections and protocol used by the :term:`device` and the :term:`DUT` to communicate, such as SPI or I²C.

    interface class
        A Python class that implements an :term:`interface` by combining gateware with host methods.

    applet
        A part of the Glasgow user interface that lets the user perform a particular task.

    applet class
        A Python class that implements an :term:`applet`.
