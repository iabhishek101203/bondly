const fs = require('node:fs');
const path = require('node:path');
const {after, before, test} = require('node:test');
const {
  assertFails,
  assertSucceeds,
  initializeTestEnvironment,
} = require('@firebase/rules-unit-testing');
const {
  collection,
  doc,
  getDoc,
  setDoc,
  updateDoc,
  serverTimestamp,
} = require('firebase/firestore');

let environment;

before(async () => {
  environment = await initializeTestEnvironment({
    projectId: 'demo-bondly',
    firestore: {
      rules: fs.readFileSync(path.join(__dirname, '..', 'firestore.rules'), 'utf8'),
    },
  });
});

after(async () => {
  await environment.cleanup();
});

test('authenticated owners can read and update nonfinancial profile fields', async () => {
  const db = environment.authenticatedContext('listener-1').firestore();
  const profile = doc(db, 'users', 'listener-1');
  await assertSucceeds(setDoc(profile, {name: 'Listener', role: 'listener'}));
  await assertSucceeds(updateDoc(profile, {name: 'Updated Listener'}));
  await assertSucceeds(getDoc(profile));
});

test('clients cannot create or mutate financial profile fields or change role', async () => {
  const db = environment.authenticatedContext('listener-2').firestore();
  await assertFails(setDoc(doc(db, 'users', 'listener-2'), {
    name: 'Listener',
    role: 'listener',
    tokens: 1000,
  }));
  const profile = doc(db, 'users', 'listener-2');
  await environment.withSecurityRulesDisabled(async (context) => {
    await setDoc(doc(context.firestore(), 'users', 'listener-2'), {
      name: 'Listener',
      role: 'listener',
      tokens: 0,
    });
  });
  await assertFails(updateDoc(profile, {tokens: 1000}));
  await assertFails(updateDoc(profile, {role: 'speaker'}));
});

test('clients cannot create financial records or publish gifts', async () => {
  const db = environment.authenticatedContext('listener-3').firestore();
  await assertFails(setDoc(doc(db, 'commissions', 'fake'), {amount: 100}));
  await assertFails(setDoc(doc(db, 'withdrawals', 'fake'), {tokenAmount: 1000}));
  await assertFails(setDoc(doc(db, 'rooms', 'room-1', 'gifts', 'fake'), {tokens: 10}));
});

test('chat messages remain available only to chat participants', async () => {
  const sender = environment.authenticatedContext('sender').firestore();
  const other = environment.authenticatedContext('other').firestore();
  const stranger = environment.authenticatedContext('stranger').firestore();
  const chat = doc(sender, 'chats', 'sender_other');
  await assertSucceeds(setDoc(chat, {
    participants: ['sender', 'other'],
    lastMessage: 'hello',
    lastSenderId: 'sender',
    lastMessageTime: serverTimestamp(),
  }));
  const message = doc(collection(sender, 'chats', 'sender_other', 'messages'));
  await assertSucceeds(setDoc(message, {
    senderId: 'sender',
    text: 'hello',
    timestamp: serverTimestamp(),
    seen: false,
  }));
  await assertFails(getDoc(doc(stranger, 'chats', 'sender_other')));
});
