# Parish Records (سجلات الرعية)

An Arabic Odoo 20 module for a church to create, keep and print its official certificates.

## Records
- Birth and baptism certificate (شهادة ولادة وعماد)
- Free status certificate (مطلق حال)
- Marriage statement (بيان إكليل)
- Death statement (بيان وفاة)

## Features
- Personal details are filled in from Contacts.
- Arabic spelling of names is suggested and can be edited.
- Checks for gender, repeated people, dates and Arabic-only text.
- Warning when a person already has a baptism or death record.
- Buttons on a contact's page open that person's records.
- Yearly summary of baptisms, marriages and deaths.
- PDF printouts that follow the diocese's paper forms.

## Access
- **Priest / parish employee:** creates and sees their own records.
- **Diocese manager:** sees all records and the yearly summary.

## Install
1. Copy the `parish_records` folder into your Odoo addons path.
2. Update the apps list and install **سجلات الرعية**.

After pulling changes, upgrade the module.

## Tests
    odoo -d test_db -i parish_records --test-enable --stop-after-init
