# Terabox Downloader

## Description

Terabox Downloader is a tool designed to bypass download speed restrictions imposed on free accounts of the Terabox cloud storage service. The application enables users to download files from Terabox without the usual speed limitations.

**Note:** This project is currently in development.

## Features

- Download files from Terabox at maximum possible speed.
- Bypass speed restrictions imposed on free accounts.

## Requirements

- Python 3.x
- [aria2](https://aria2.github.io/) (`aria2c` must be in the PATH)

## Login

TeraBox only gives download links to logged-in users. Log in to TeraBox in a browser, copy the
value of the `ndus` cookie (or a whole Cookie-Editor JSON export) and save it in a file named
`cookie.txt` next to `terabox.py`
(or in the `TERABOX_NDUS` environment variable).

This cookie gives access to your account: never share it. `cookie.txt` is ignored by git and is
only sent to TeraBox.

## Usage

```
pip install -r requirements.txt
python terabox.py
```

## License

This project is under the [MIT License](LICENSE).

## **Usage Notice**

This project is created exclusively for educational and learning purposes. The provided code is offered "as is" without any warranty of its functionality or suitability for any specific purpose.

I am not responsible for any misuse, damage, or consequences that may arise from the use of this project. It is the user's responsibility to use it appropriately and within legal and ethical limits.
