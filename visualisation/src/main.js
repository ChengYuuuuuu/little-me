import './style.css';
import './food.css';
import './evolution.css';
import {createPetApp} from './petMain.js';

document.body.classList.toggle('device',location.pathname==='/device');
createPetApp(document.querySelector('#app'));
