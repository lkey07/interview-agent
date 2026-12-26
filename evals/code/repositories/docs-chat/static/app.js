document.getElementById('form').addEventListener('submit', async (event) => {
  event.preventDefault();
  const question = new FormData(event.target).get('question');
  const response = await fetch('/ask', {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ question }),
  });
  document.getElementById('answer').textContent = (await response.json()).answer;
});
