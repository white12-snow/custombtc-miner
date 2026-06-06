# Minimal context module required by btcminer.py
# This file provides default values so the miner can run for testing

fShutdown = False
listfThreadRunning = [False, False]

# Default compact difficulty bits (hex string)
nbits = '1a00ffff'

# Extranonce (sizes and initial values)
extranonce2_size = 4
extranonce1 = ''
extranonce2 = ''

# Coinbase pieces and merkle branch (populated by pool responses)
coinb1 = ''
coinb2 = ''
merkle_branch = []

# Job / block identifiers
prevhash = ''
updatedPrevHash = ''
job_id = ''

version = '00000001'
ntime = '00000000'
clean_jobs = False
sub_details = None

# Per-height best difficulty tracker
nHeightDiff = {}

# Tuning: sleep between hash attempts (seconds)
# Set this to a small number for faster hashing or larger to throttle
hash_sleep = 0.0001
