LUSINE ATM  -  ROYAL AURORA EDITION
Designed & built by Anjan Kumar Balaga
==================================================

WHAT IS NEW IN THIS VERSION
 1. ONE login page for admin AND customers (no separate admin page).
      - Type digits in the "ATM Card Number" box  -> customer  (max 12 digits, PIN = 4 digits)
      - Type an admin NAME in the same box        -> admin     (max 18 characters, password = 8 characters)
        When you press Tab / Enter, the second box changes by itself:
        admin name found  -> "Admin Password" (8 characters)
        not an admin      -> "ATM PIN" (4 digits)
 2. WITHDRAW: no balance shown. Minimum 100, maximum 10,000, must be a multiple of 100
    (ATM pays in 100 / 200 / 500 notes). Wrong amounts (99, 879, 666, 54 ...) show a pop-up message.
 3. DEPOSIT: enter the amount + how many 100 / 200 / 500 notes.
    Accepted only when  amount == (100s x 100) + (200s x 200) + (500s x 500).
 4. ADMIN pages show every customer's GENDER (Male / Female).
    PINs are stored ENCRYPTED, so nobody can read them. If a customer forgets the PIN,
    the admin clicks "RESET PIN" (Approve / Reject page) and gets a NEW 4-digit PIN to give them.
 5. ADMIN can UPDATE a customer: name, gender, date of birth, email, mobile, address and
    account status (Active / Suspended / Inactive). Customers page -> "Update" button,
    or the quick status drop-down in the table. Suspended / Inactive customers cannot log in.
 6. New theme (Royal Aurora), new AK font, bigger moving dot.
 7. SECURITY (added): every form now has a hidden CSRF token, and 5 wrong tries on one card number /
    admin name lock that login for 10 minutes (restart of the website also clears the lock).
    IMPORTANT: change the default admin password (Admin@12) before showing this to anyone -
    set ADMIN_PASSWORD (exactly 8 characters) in .env BEFORE the first run, or use reset_admin_password.py.
    Never upload the .env file to GitHub (the included .gitignore already blocks it).

ADMIN LOGIN (created automatically the first time)
    On the normal login page:   Name: admin      Password: Admin@12   (exactly 8 characters)
    (If you used the old version, START.bat changes the old password Admin@123 to Admin@12.)
    Sub-admins: Admin Dashboard -> Sub-Admins. Name 4-18 characters, password exactly 8 characters.

==================================================
HOW TO RUN  (Windows)

 EASY WAY
   1. Extract the zip.  2. Start MySQL.  3. Check DB_PASSWORD in the ".env" file.
   4. Double-click START.bat   (browser opens at http://127.0.0.1:5000)

 MANUAL WAY (Command Prompt, inside the LUSINE_ATM folder)
   python -m venv myenv
   myenv\Scripts\activate
   pip install -r requirements.txt
   python setup_database.py
   python app.py
   -> open http://127.0.0.1:5000

 NEXT TIME
   cd LUSINE_ATM
   myenv\Scripts\activate
   python app.py

 If the design looks old press Ctrl + F5.   To stop the website press Ctrl + C.

 MAC / LINUX
   python3 -m venv myenv
   source myenv/bin/activate
   pip install -r requirements.txt
   python setup_database.py
   python app.py
==================================================

 PUBLIC LINK FOR EVERYONE:  read HOW_TO_GET_PUBLIC_LINK.txt
