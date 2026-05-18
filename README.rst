REST API Manager
================================================================

A powerful and secure REST API framework for Odoo 18 that allows dynamic interaction with any model using standard HTTP methods (GET, POST, PUT, DELETE).

This module also includes API key-based authentication and built-in rate limiting for production-grade API control.

.. role:: raw-html(raw)
   :format: html

**Table of contents**

.. contents::
   :local:

Installation
================================================================

**To install this, follow below steps:**

* Simply mount this module as an Odoo custom module
* Install the module from the **Apps** menu

Usage
================================================================

**How to use this module:**

Go to **REST API Manager → API Keys**

.. image:: rest_api_manager/static/src/images/API_key.png
   :alt: API Key Screen
   :width: 300px

.. note::
   Please make sure debug mode is enabled to view the API Key.

After creating an API key, navigate to the **Explorer** menu and paste the API key.

Then select the model and choose the method (GET), apply pagination and filters, and copy the cURL command.

.. image:: rest_api_manager/static/src/images/get_method.png
   :alt: GET Method
   :width: 300px

After that, go to Postman, paste the cURL command, and click the **Send** button to get the response.

.. image:: rest_api_manager/static/src/images/Postman_get_method.png
   :alt: Postman GET
   :width: 300px

For POST/PUT:

Select the model and then choose the method (POST/PUT). Required fields will automatically appear. Enter values and copy the cURL command.

.. image:: rest_api_manager/static/src/images/update_method.png
   :alt: POST/PUT Method
   :width: 300px

For DELETE:

Select the model and then choose the method (DELETE). Enter the record ID and copy the cURL command.

.. image:: rest_api_manager/static/src/images/delete_method.png
   :alt: DELETE Method
   :width: 300px

Information
------------------------------

Restricted models are blocked automatically:

- ir.*
- base.*
- res.users
- res.groups
- mail.message
- bus.*

Additional protections:

- Access rights validation
- API key expiration support
- Rate limiting
- Safe field filtering

Change logs
================================================================

18.0.1.0.0
*****************

* ``Added`` REST API Manager
* ``Added`` [30-04-2026] API Key management feature

Support
================================================================

`Techinfini Solutions Pvt Ltd <https://techinfini.in/>`_