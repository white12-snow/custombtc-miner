import binascii
import hashlib
import json
import logging
import random
import socket
import time
import traceback
from datetime import datetime
from signal import SIGINT , signal

import requests
from colorama import Back , Fore , Style

logging.basicConfig(level=logging.INFO, filename='miner.log', format='%(asctime)s %(message)s')

# Inlined context (previously in context.py) to avoid external module dependency
# Shared runtime state used across threads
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
current_difficulty = None
pool_subscriptions = []
pool_capabilities = {}

# Per-height best difficulty tracker
nHeightDiff = {}

# Tuning: sleep between hash attempts (seconds)
# Set this to a small number for faster hashing or larger to throttle
hash_sleep = 0.0000001


sock = None
recv_buffer = ''

def timer() :
    tcx = datetime.now().time()
    return tcx

# Changed this Address And Insert Your BTC Wallet

address = 'white1snow' 

# Pool connection (change to your preferred pool)
pool_host = 'stratum.braiins.com'
pool_port = 3333

# Subscribe capabilities to request from pool
subscribe_caps = ["xnsub", "versionbits", "clean_jobs", "workid", "longpoll", "text"]

# Miner identity
miner_name = 'snow'
worker_name = miner_name
authorize_username = f"{address}.{worker_name}"

print(Back.BLUE , Fore.WHITE , 'BTC WALLET:' , Fore.BLACK , str(address) , Style.RESET_ALL)
print(Back.GREEN , Fore.BLACK , 'MINER NAME:' , Fore.WHITE , miner_name , Style.RESET_ALL)
print(Back.CYAN , Fore.BLACK , 'AUTHORIZE AS:' , Fore.WHITE , authorize_username , Style.RESET_ALL)


def handler(signal_received , frame) :
    # Handle any cleanup here
    global fShutdown
    fShutdown = True
    print(Fore.MAGENTA , '[' , timer() , ']' , Fore.YELLOW , 'Terminating Miner, Please Wait..')


def logg(msg) :
    # basic logging
    logging.info(msg)


def print_pool_response(prefix, raw):
    try:
        if isinstance(raw, bytes):
            text = raw.decode(errors='ignore')
        else:
            text = str(raw)
        try:
            parsed = json.loads(text)
            pretty_text = json.dumps(parsed, indent=2)
            print(Fore.MAGENTA , '[' , timer() , ']' , Fore.GREEN , prefix , Fore.CYAN)
            for line in pretty_text.split('\n'):
                print(Fore.CYAN , line, flush=True)
            logg('[*] {} {}'.format(prefix, json.dumps(parsed)))
        except (json.JSONDecodeError, ValueError):
            print(Fore.MAGENTA , '[' , timer() , ']' , Fore.GREEN , prefix , Fore.CYAN , text, flush=True)
            logg('[*] {} {}'.format(prefix, text))
    except Exception:
        pass


def get_current_block_height() :
    # returns the current network height
    r = requests.get('https://blockchain.info/latestblock')
    return int(r.json()['height'])


def check_for_shutdown():
    # handle shutdown for non-threaded mode
    return fShutdown


def validate_job_data():
    """Validate that all required mining job data is present and correctly formatted."""
    if not job_id:
        return False, 'job_id is empty'
    if not prevhash or len(prevhash) != 64:
        return False, f'prevhash invalid (len={len(prevhash) if prevhash else 0}, expected 64)'
    if not coinb1 or not coinb2:
        return False, 'coinb1 or coinb2 is empty'
    if not isinstance(merkle_branch, list):
        return False, 'merkle_branch is not a list'
    if not version or len(version) != 8:
        return False, f'version invalid (len={len(version) if version else 0}, expected 8)'
    if not nbits or len(nbits) != 8:
        return False, f'nbits invalid (len={len(nbits) if nbits else 0}, expected 8)'
    if not ntime or len(ntime) != 8:
        return False, f'ntime invalid (len={len(ntime) if ntime else 0}, expected 8)'
    return True, 'valid'



def bitcoin_miner(restarted = False) :
    global prevhash, updatedPrevHash, nHeightDiff, job_id, extranonce2, extranonce1, coinb1, coinb2, merkle_branch, version, nbits, ntime, clean_jobs, hash_sleep, sock
    if restarted :
        logg('\n[*] Bitcoin Miner restarted')
        print(Fore.MAGENTA , '[' , timer() , ']' , Fore.YELLOW , 'Programmer = Mmdrza.Com')
        print(Fore.MAGENTA , '[' , timer() , ']' , Fore.BLUE , '[*] Bitcoin Miner Restarted')
        time.sleep(5)

    valid, reason = validate_job_data()
    if not valid:
        logg(f'[*] Invalid job data: {reason}')
        print(Fore.MAGENTA , '[' , timer() , ']' , Fore.RED , f'[!] Invalid job: {reason}')
        return None

    target_hex = (nbits[2 :] + '00' * (int(nbits[:2] , 16) - 3)).zfill(64)
    target = int(target_hex, 16)
    extranonce2 = hex(random.randint(0 , 2 ** 32 - 1))[2 :].zfill(2 * extranonce2_size)  # create random

    coinbase = coinb1 + extranonce1 + extranonce2 + coinb2
    coinbase_hash_bin = hashlib.sha256(hashlib.sha256(binascii.unhexlify(coinbase)).digest()).digest()

    merkle_root = coinbase_hash_bin
    for h in merkle_branch :
        merkle_root = hashlib.sha256(hashlib.sha256(merkle_root + binascii.unhexlify(h)).digest()).digest()

    merkle_root = binascii.hexlify(merkle_root).decode()
    # convert merkle root to little-endian byte order
    try:
        pairs = [merkle_root[i:i+2] for i in range(0, len(merkle_root), 2)]
        pairs.reverse()
        merkle_root = ''.join(pairs)
    except Exception:
        # fallback: keep as-is
        pass

    work_on = get_current_block_height()

    nHeightDiff[work_on + 1] = 0

    _diff = int("00000000FFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFF" , 16)

    logg('[*] Working to solve block with height {}'.format(work_on + 1))
    print(Fore.MAGENTA , '[' , timer() , ']' , Fore.YELLOW , '[*] Working to solve block with ' , Fore.RED ,
          'height {}'.format(work_on + 1))
    print(Fore.MAGENTA , '[' , timer() , ']' , Fore.GREEN , '[*] Job:' , Fore.CYAN , job_id , Fore.GREEN , 'prevhash:' , Fore.CYAN , prevhash)
    print(Fore.MAGENTA , '[' , timer() , ']' , Fore.GREEN , '[*] ntime:' , Fore.CYAN , ntime , Fore.GREEN , 'nbits:' , Fore.CYAN , nbits)

    nonce = 0
    spinner = ['|','/','-','\\']
    spinner_idx = 0
    last_print_time = 0.0
    first_loop = True

    while True :
        if check_for_shutdown():
            break
        if first_loop:
            print('Miner loop active for job {} with prevhash {}'.format(job_id, prevhash), flush=True)
            first_loop = False
        # poll socket for any incoming messages and update job data
        alive = drain_socket()
        if not alive:
            logg('[*] Socket disconnected; retrying subscription')
            return 'restart'

        if prevhash != updatedPrevHash :
            logg('[*] New block {} detected on network '.format(prevhash))
            print(Fore.YELLOW , '[' , timer() , ']' , Fore.MAGENTA , '[*] New block {} detected on' , Fore.BLUE ,
                ' network '.format(prevhash))
            logg('[*] Best difficulty will trying to solve block {} was {}'.format(work_on + 1 ,
                                                             nHeightDiff[work_on + 1]))
            print(Fore.MAGENTA , '[' , timer() , ']' , Fore.GREEN , '[*] Best difficulty will trying to solve block' ,
                Fore.WHITE , ' {} ' , Fore.BLUE ,
                'was {}'.format(work_on + 1 ,
                            nHeightDiff[work_on + 1]))
            updatedPrevHash = prevhash
            return 'restart'  # indicate restart requested

        nonce += 1
        nonce_hex = hex(nonce)[2:].zfill(8)
        # ensure prevhash is little-endian (pool may send big-endian)
        try:
            prevhash_le_pairs = [prevhash[i:i+2] for i in range(0, len(prevhash), 2)]
            prevhash_le = ''.join(prevhash_le_pairs[::-1])
        except Exception:
            prevhash_le = prevhash

        blockheader = version + prevhash_le + merkle_root + ntime + nbits + nonce_hex
        header_bytes = binascii.unhexlify(blockheader)
        hash = hashlib.sha256(hashlib.sha256(header_bytes).digest()).digest()
        hash = binascii.hexlify(hash).decode()

        # show a frequent status line (spinner, nonce, short hash) every 0.1s
        try:
            now = time.time()
            if now - last_print_time >= 0.1:
                short_hash = hash[:16]
                print('\rHashing {} nonce={} hash={} '.format(spinner[spinner_idx], nonce_hex, short_hash), end='', flush=True)
                spinner_idx = (spinner_idx + 1) % len(spinner)
                last_print_time = now
        except Exception:
            pass
        # also print a plain line periodically so the output is clearly visible

        # Logg all hashes that start with 7 zeros or more
        if hash.startswith('0000000') :
            logg('[*] New hash: {} for block {}'.format(hash , work_on + 1))
            print(Fore.MAGENTA , '[' , timer() , ']' , Fore.YELLOW , '[*] New hash:' , Fore.WHITE , ' {} for block' ,
                  Fore.WHITE ,
                  ' {}'.format(hash , work_on + 1))
            print(Fore.MAGENTA , '[' , timer() , ']' , Fore.BLUE , 'Hash:' , str(hash))
        this_hash = int(hash , 16)

        difficulty = _diff / this_hash if this_hash != 0 else 0

        if nHeightDiff.get(work_on + 1, 0) < difficulty :
            # new best difficulty for block at x height
            nHeightDiff[work_on + 1] = difficulty

        if this_hash < target :
            logg('[*] Block {} solved.'.format(work_on + 1))
            # stop spinner line and move to a fresh line
            try:
                print('\r', end='')
                print('')
            except Exception:
                pass

            print(Fore.MAGENTA , '[' , timer() , ']' , Fore.YELLOW , '[*] Block {} solved.'.format(work_on + 1))
            logg('[*] Block hash: {}'.format(hash))
            print(Fore.YELLOW)
            print(Fore.MAGENTA , '[' , timer() , ']' , Fore.YELLOW , '[*] Block hash: {}'.format(hash))
            logg('[*] Blockheader: {}'.format(blockheader))

            print(Fore.YELLOW , '[*] Blockheader: {}'.format(blockheader))
            submit_payload = {
                "params": [authorize_username, job_id, extranonce2, ntime, nonce_hex],
                "id": 1,
                "method": "mining.submit"
            }
            payload = (json.dumps(submit_payload) + "\n").encode('utf-8')
            logg('[*] Payload: {}'.format(payload))
            print(Fore.MAGENTA , '[' , timer() , ']' , Fore.BLUE , '[*] Payload:' , Fore.GREEN , ' {}'.format(payload))
            try:
                sock.setblocking(True)
                sock.settimeout(10.0)
                sock.sendall(payload)
                ret = sock.recv(4096)
                print_pool_response('[*] Submit Response:', ret)
            except BlockingIOError:
                logg('[*] No submit response available immediately')
                ret = b''
            except Exception as e:
                logg('[*] Error sending payload: %s' % e)
                ret = b''
                print_pool_response('[*] Submit Response:', str(e))
            finally:
                try:
                    sock.setblocking(False)
                    sock.settimeout(None)
                except Exception:
                    pass
            logg('[*] Pool response: {}'.format(ret))
            try:
                parsed_ret = json.loads(ret.decode() if isinstance(ret, bytes) else str(ret))
            except Exception:
                parsed_ret = None
            if isinstance(parsed_ret, dict):
                if parsed_ret.get('result') is False or parsed_ret.get('error') not in (None, [], [None], [None, None]):
                    print_pool_response('[*] Submit failed:', parsed_ret)
                else:
                    print_pool_response('[*] Submit succeeded:', parsed_ret)
            else:
                print_pool_response('[*] Submit raw response:', ret)
            try:
                print('submitted', ret)
            except Exception:
                pass
            return 'solved'
        time.sleep(hash_sleep)

def block_listener(t) :
    # perform subscribe/authorize and return initial job information
    global sock, recv_buffer, job_id, prevhash, coinb1, coinb2, merkle_branch, version, nbits, ntime, clean_jobs, extranonce1, extranonce2_size, sub_details, updatedPrevHash, current_difficulty, pool_subscriptions, pool_capabilities
    recv_buffer = ''
    pool_subscriptions.clear()
    pool_capabilities.clear()
    # perform subscribe/authorize and wait for initial mining.notify
    while not fShutdown:
        sock = socket.socket(socket.AF_INET , socket.SOCK_STREAM)
        try:
            sock.connect((pool_host, pool_port))
            sock.settimeout(15.0)

            subscribe_msg = json.dumps({
                "id": 1,
                "method": "mining.subscribe",
                "params": ["", subscribe_caps]
            }) + '\n'
            print_pool_response('Request:', subscribe_msg)
            sock.sendall(subscribe_msg.encode())

            authorize_msg = ('{"params": ["' + authorize_username + '", "password"], "id": 2, "method": "mining.authorize"}\n').encode()
            print_pool_response('Request:', authorize_msg)
            sock.sendall(authorize_msg)

            data = ''
            start = time.time()
            subscribe_ok = False
            authorize_ok = False
            notify_received = False
            while time.time() - start < 15.0:
                try:
                    chunk = sock.recv(8192).decode(errors='ignore')
                except socket.timeout:
                    break
                except Exception:
                    chunk = ''
                if not chunk:
                    time.sleep(0.1)
                    continue
                data += chunk
                parts = data.split('\n')
                complete, data = parts[:-1], parts[-1]
                for line in complete:
                    if len(line.strip()) == 0:
                        continue
                    print_pool_response('Pool Response:', line)
                    try:
                        j = json.loads(line)
                    except Exception:
                        continue
                    if isinstance(j, dict):
                        if j.get('id') == 1:
                            if 'error' in j and j['error'] not in (None, [], [None], [None, None]):
                                print_pool_response('Subscribe error:', j['error'])
                                subscribe_ok = False
                            elif 'result' in j and j['result'] is not False:
                                subscribe_ok = True
                                try:
                                    result = j['result']
                                    if isinstance(result, list) and len(result) >= 3:
                                        subs, extranonce1, extranonce2_size = result[0], result[1], result[2]
                                        if isinstance(subs, list):
                                            pool_subscriptions[:] = subs
                                            for cap in pool_subscriptions:
                                                if isinstance(cap, list) and len(cap) >= 1:
                                                    pool_capabilities[cap[0]] = cap[1] if len(cap) > 1 else None
                                        sub_details = subs
                                except Exception:
                                    pass
                        elif j.get('id') == 2:
                            if 'error' in j and j['error'] not in (None, [], [None], [None, None]):
                                print_pool_response('Authorize error:', j['error'])
                                authorize_ok = False
                            elif 'result' in j and j['result'] is not False:
                                authorize_ok = True
                        elif j.get('method') == 'mining.set_difficulty':
                            try:
                                current_difficulty = j['params'][0]
                                print_pool_response('[*] Difficulty updated', current_difficulty)
                            except Exception:
                                pass
                        elif j.get('method') == 'mining.notify':
                            try:
                                params = j.get('params', [])
                                if not isinstance(params, list) or len(params) < 9:
                                    print_pool_response('[!] Invalid mining.notify params count', f'expected 9, got {len(params) if isinstance(params, list) else "non-list"}')
                                    logg('[!] Invalid mining.notify: {}'.format(json.dumps(j)))
                                    continue
                                job_id, prevhash, coinb1, coinb2, merkle_branch, version, nbits, ntime, clean_jobs = params[0:9]
                                if not all(isinstance(p, str) for p in [job_id, prevhash, coinb1, coinb2, version, nbits, ntime]):
                                    print_pool_response('[!] Invalid mining.notify param types', 'some params are not strings')
                                    logg('[!] Type check failed for mining.notify')
                                    continue
                                if not isinstance(merkle_branch, list):
                                    print_pool_response('[!] merkle_branch is not a list', type(merkle_branch).__name__)
                                    continue
                                updatedPrevHash = prevhash
                                notify_received = True
                                logg('[*] Valid mining.notify received: job_id={} clean_jobs={}'.format(job_id, clean_jobs))
                            except Exception as e:
                                print_pool_response('[!] mining.notify parse error', str(e))
                                logg('[!] Exception parsing mining.notify: {}'.format(str(e)))
                                continue
                if subscribe_ok and authorize_ok and notify_received:
                    sock.setblocking(False)
                    recv_buffer = data
                    return True
            if not (subscribe_ok and authorize_ok):
                print_pool_response('Handshake failed, retrying:', 'subscribe_ok={} authorize_ok={}'.format(subscribe_ok, authorize_ok))
            else:
                print_pool_response('Waiting for mining.notify after successful handshake', '')
            sock.close()
            time.sleep(5)
            continue
        except Exception as e:
            print_pool_response('Connection error:', str(e))
            try:
                sock.close()
            except Exception:
                pass
            time.sleep(5)
            continue
        finally:
            try:
                if sock is not None:
                    sock.settimeout(None)
            except Exception:
                pass
    return False


def drain_socket():
    """Read available data from non-blocking socket and process complete JSON lines."""
    global recv_buffer, sock, job_id, prevhash, coinb1, coinb2, merkle_branch, version, nbits, ntime, clean_jobs, updatedPrevHash, current_difficulty
    if sock is None:
        return False
    try:
        while True:
            data = sock.recv(8192)
            if not data:
                print_pool_response('[*] Connection closed by pool', '')
                return False
            data = data.decode(errors='ignore')
            recv_buffer += data
            parts = recv_buffer.split('\n')
            complete, recv_buffer = parts[:-1], parts[-1]
            for line in complete:  
                if len(line.strip()) == 0:
                    continue
                print_pool_response('Pool Response:', line)
                try:
                    j = json.loads(line)
                except Exception:
                    continue
                if isinstance(j, dict):
                    if j.get('method') == 'mining.set_difficulty':
                        try:
                            current_difficulty = j['params'][0]
                            print_pool_response('[*] Difficulty updated', current_difficulty)
                        except Exception:
                            pass
                    elif j.get('method') == 'mining.notify':
                        try:
                            params = j.get('params', [])
                            if not isinstance(params, list) or len(params) < 9:
                                print_pool_response('[!] Invalid mining.notify in drain', f'param count: {len(params) if isinstance(params, list) else "N/A"}')
                                continue
                            job_id, prevhash, coinb1, coinb2, merkle_branch, version, nbits, ntime, clean_jobs = params[0:9]
                            if not all(isinstance(p, str) for p in [job_id, prevhash, coinb1, coinb2, version, nbits, ntime]):
                                continue
                            if not isinstance(merkle_branch, list):
                                continue
                            updatedPrevHash = prevhash
                            logg('[*] Job update from pool: {}'.format(job_id))
                        except Exception as e:
                            logg('[!] Error updating job from mining.notify: {}'.format(str(e)))
                            continue
        return True
    except BlockingIOError:
        return True
    except Exception as e:
        print_pool_response('[*] Socket drain error:', str(e))
        return False


# Threading removed: run subscribe and miner sequentially


def StartMining() :
    logg("[*] Subscribe - single-threaded mode")
    print(Fore.MAGENTA , "[" , timer() , "]" , Fore.GREEN , "[*] Subscribe - single-threaded mode")
    ok = block_listener(None)
    if not ok:
        logg("[*] Subscribe failed")
        return
    logg("[*] Snow Miner Starting")
    print(Fore.MAGENTA , "[" , timer() , "]" , Fore.GREEN , "[*] Snow Miner Starting")
    print(Fore.BLUE , '--------------~~( ' , Fore.YELLOW , 'S N O W . M i N E R' , Fore.BLUE , ' )~~--------------')
    if pool_capabilities:
        print(Fore.MAGENTA , "[" , timer() , "]" , Fore.YELLOW , "[*] Pool Capabilities:")
        for cap_name, cap_id in pool_capabilities.items():
            print(Fore.MAGENTA , "  " , Fore.CYAN , f"{cap_name}: {cap_id}")
    if current_difficulty:
        print(Fore.MAGENTA , "[" , timer() , "]" , Fore.YELLOW , f"[*] Current Difficulty: {current_difficulty}")

    # run mining loop until shutdown
    while not fShutdown:
        try:
            status = bitcoin_miner(restarted=False)
            if status == 'restart':
                # new block detected, refresh job data from pool
                ok = block_listener(None)
                if not ok:
                    logg('[*] Failed to refresh subscription after restart')
                    break
            elif status == 'solved':
                # we solved a block; continue mining (pool will send new notify)
                logg('[*] Block solved; waiting for pool notify')
                time.sleep(1)
            else:
                # None or unexpected
                time.sleep(1)
        except Exception as e:
            logg('[*] Miner() exception: %s' % e)
            traceback.print_exc()
            time.sleep(1)


if __name__ == '__main__' :
    signal(SIGINT , handler)
    StartMining()
