NAYEEM AI — GitHub Upload Package

ফাইলের অবস্থান:
- index.html (Repository-এর মূল ফোল্ডার)
- main.py (Repository-এর মূল ফোল্ডার)
- requirements.txt (Repository-এর মূল ফোল্ডার)
- assets/nayeem-logo.png (assets ফোল্ডারের ভেতরে)

GitHub-এ ZIP ফাইলটি সরাসরি upload করলেই কোড চালু হবে না। ZIP extract করে ভেতরের ফাইলগুলো নির্দিষ্ট জায়গায় upload করতে হবে। পুরোনো index.html এবং main.py replace করুন। assets ফোল্ডারে লোগো রাখুন।

Render Start Command:
uvicorn main:app --host 0.0.0.0 --port $PORT

সতর্কতা: এই প্যাকেজ UI ও backend API দেয়। Amar Club-এর যাচাইকৃত live data connector এখানে নেই; তাই live source যুক্ত না হওয়া পর্যন্ত WAIT দেখাবে। Confidence কেবল backend-এ যাচাইকৃত analysis confidence পাঠানো হলে দেখাবে।
