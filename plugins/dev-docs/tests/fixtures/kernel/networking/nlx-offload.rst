.. SPDX-License-Identifier: GPL-2.0

.. _nlx_offload:

=====================
NLX checksum offload
=====================

This fake document explains how a pretend driver advertises checksum offload
through the nlx family.

Feature bits
============

Drivers set ``NLX_FEAT_CSUM_TX`` and ``NLX_FEAT_CSUM_RX`` in their feature mask.
User space reads the mask with :c:func:`nlx_link_get_features`.

Turning offload off
-------------------

Clear the bit and send ``NLX_CMD_SETFEAT``. The driver must answer within
one jiffy or the request times out with ``ETIMEDOUT``.

Debugging
=========

Set ``nlx.debug=1`` on the kernel command line to log every feature change.
