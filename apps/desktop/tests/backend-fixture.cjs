// Child process for exercise of the actual launcher pipes, handshake and restart.
const http = require('node:http');

const mode = process.argv[2];
const expected = process.env.VISIONSTUDIO_DESKTOP_SESSION;
if (mode === 'bad-port') {
  console.log('VISIONSTUDIO_READY 99999');
  process.stdin.resume();
} else if (mode === 'no-ready') {
  process.stdin.resume();
} else {
  const server = http.createServer((request, response) => {
    if (request.headers['x-visionstudio-session'] !== expected || mode === 'reject-health') {
      response.writeHead(403).end();
    } else if (request.url === '/exit') {
      response.end();
      setImmediate(() => process.exit(42));
    } else {
      response.writeHead(200, { 'Content-Type': 'application/json' }).end('{"status":"ok"}');
    }
  });
  server.listen(0, '127.0.0.1', () => console.log(`VISIONSTUDIO_READY ${server.address().port}`));
  process.stdin.on('end', () => { server.close(); server.closeAllConnections(); });
  process.stdin.resume();
}
